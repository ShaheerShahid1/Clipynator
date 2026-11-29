"""Task 4: the Pillow heading layer is overlaid on the export graph (styling.Plan._heading_graph); the ASS heading
steps aside for new looks whose text can be drawn."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from PIL import Image
import captions
import frames
import headings
import hooks
import layouts
import styling

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

ROOT = Path(__file__).resolve().parent.parent
RECTS = [(0, 0, 480, 270), (480, 0, 1440, 1080)]
WORDS = [{'start': .2, 'end': .6, 'text': 'granny'}, {'start': .6, 'end': 1.0, 'text': 'is'}, {'start': 1.0, 'end': 1.5, 'text': 'chasing'}]
HINDI = 'दादी GTA में'


class Base(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)
        self.src = str(self.data / 'missing.mp4')
        info = mock.patch('styling.source_info', return_value=(30.0, True))
        info.start()
        self.addCleanup(info.stop)

    def base(self, body=None):
        return layouts.render_graph('stack', RECTS, .32, 1080, 1920, '', frames.layout_frame(body or {}, 'stack', 1080))

    def build(self, body, text):
        """(plan, input graph, output graph) the way app.start_export builds them."""
        p = styling.plan(body, self.data)
        g = self.base(body)
        p.data = self.data
        p.job = 'job'
        p.hook_text = text
        return p, g, p.graph(g, self.src, 1080, 1920, 5.0)


class PlanSettings(Base):
    def test_old_look_no_plan(self):
        self.assertIsNone(styling.plan({}, self.data))
        self.assertIsNone(styling.plan({'hook_style': 'neon', 'hook_in': 'drop', 'hook_c1': '#000000'}, self.data))

    def test_new_look_makes_plan(self):
        p = styling.plan({'hook_style': 'glass'}, self.data)
        self.assertIsInstance(p, styling.Plan)
        self.assertEqual((p.layout, p.top, p.hook_seconds, p.hook_on), ('stack', .32, 8.0, True))
        self.assertFalse(hasattr(p, 'name_text'))
        self.assertIsNone(styling.plan({'hook_style': 'glass', 'hook_enabled': False}, self.data))

    def test_plan_defaults(self):
        p = styling.Plan({'template': 'none', 'bg_mode': None, 'padding': 0, 'watermark': None, 'music': None, 'credit': '',
                          'outro_text': ''})
        self.assertIsNone(p.heading)
        self.assertEqual(p.hook_text, '')
        self.assertFalse(p.active)


class HeadingGraph(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch('headings.render', return_value=headings.HeadLayer('h.mov', 10, 659, .8))
        self.render = patcher.start()
        self.addCleanup(patcher.stop)

    def test_heading_graph(self):
        p, g, out = self.build({'hook_style': 'glass'}, 'Granny chases me')
        self.assertTrue(out.endswith(';[1:v]format=rgba,tpad=stop_mode=clone:stop_duration=7.500,fade=t=out:st=8.000:d=0.3:alpha=1[hdlayer]'
                                     ';[hdbase][hdlayer]overlay=10:659:eof_action=pass[base]'), out[-300:])
        self.assertTrue(out.endswith('overlay=10:659:eof_action=pass[base]'))
        self.assertIn('tpad=stop_mode=clone:stop_duration=7.500', out)
        self.assertIn('fade=t=out:st=8.000:d=0.3:alpha=1', out)
        self.assertEqual(out.count('[base]'), 1)
        self.assertEqual(p.inputs, ['-i', 'h.mov'])
        args = self.render.call_args.args
        self.assertEqual(args[0]['hook_style'], 'glass')
        self.assertEqual(args[1:], ('Granny chases me', 'stack', .32, 1080, 1920, 30, self.data))

    def test_hold_never_negative(self):
        self.render.return_value = headings.HeadLayer('h.mov', 0, 0, 3.0)
        _, _, out = self.build({'hook_style': 'glass', 'hook_duration': 2}, 'Granny')
        self.assertIn('stop_duration=0.000', out)
        self.assertIn('fade=t=out:st=2.000:d=0.3', out)

    def test_no_text_no_layer(self):
        for text in ('', '   ', HINDI):
            with self.subTest(text=text):
                p, g, out = self.build({'hook_style': 'glass'}, text)
                self.assertEqual(out, g)
                self.assertEqual(p.inputs, [])
        self.render.assert_not_called()

    def test_template_has_no_heading(self):
        p, g, out = self.build({'hook_style': 'glass', 'template': 'x_dark'}, 'Granny chases me')
        self.assertNotIn('hdlayer', out)
        self.render.assert_not_called()

    def test_frame_then_heading(self):
        body = {'hook_style': 'glass', 'frame_style': 'neon', 'layout': 'stack', 'top': .32}
        with mock.patch('frames.render', return_value=frames.FrameLayer(str(self.data / 'frame.mov'), 0, 0, False)), \
                mock.patch.object(styling.Plan, '_mask_png', return_value=self.data / 'mask.png'):
            p, g, out = self.build(body, 'Granny chases me')
        self.assertIn('frlayer', out)
        self.assertLess(out.index('frlayer'), out.index('hdlayer'))
        self.assertEqual(p.inputs[-2:], ['-i', 'h.mov'])
        self.assertEqual(out.count('[base]'), 1)


class AssStepsAside(unittest.TestCase):
    def test_events_step_aside(self):
        self.assertEqual(hooks.events(['GRANNY CHASES ME'], 1080, 1920, 300, 1, {'hook_style': 'glass'}), [])
        self.assertTrue(hooks.events(['GRANNY CHASES ME'], 1080, 1920, 300, 1, {'hook_style': 'box'}))

    def test_non_latin_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            captions.write(WORDS, 'karaoke', Path(d), 'g', hook=HINDI, appearance={'hook_style': 'glass'})
            text = (Path(d) / 'g.ass').read_text(encoding='utf-8')
        self.assertTrue(any(line.startswith('Dialogue:') and ',Hook,,' in line and 'दादी' in line for line in text.splitlines()))
        # the only undrawable character sits past the 3rd wrapped line: ASS must still draw the heading, and Pillow must refuse
        late = 'UNBELIEVABLE CLUTCHING MOMENTS EVERYWHERE TONIGHT ПРИВЕТ'
        self.assertFalse(headings.drawable(headings.clean(late)))
        with tempfile.TemporaryDirectory() as d:
            captions.write(WORDS, 'karaoke', Path(d), 'g', hook=late, appearance={'hook_style': 'glass'})
            text = (Path(d) / 'g.ass').read_text(encoding='utf-8')
        self.assertTrue(any(line.startswith('Dialogue:') and ',Hook,,' in line for line in text.splitlines()))
        data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, data, True)
        p = styling.plan({'hook_style': 'glass'}, data)
        p.data, p.hook_text = data, late
        g = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '')
        with mock.patch('styling.source_info', return_value=(30.0, True)), mock.patch('headings.render') as render:
            self.assertNotIn('hdlayer', p.graph(g, 'x.mp4', 1080, 1920, 5.0))
        render.assert_not_called()

    def test_non_latin_plan_has_no_layer(self):
        data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, data, True)
        p = styling.plan({'hook_style': 'glass'}, data)
        p.data, p.hook_text = data, HINDI
        g = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '')
        with mock.patch('styling.source_info', return_value=(30.0, True)), mock.patch('headings.render') as render:
            self.assertNotIn('hdlayer', p.graph(g, 'x.mp4', 1080, 1920, 5.0))
        render.assert_not_called()

    def test_app_passes_hook_text(self):
        self.assertIn('plan.hook_text=hook_text', (ROOT / 'app.py').read_text(encoding='utf-8'))


class EncodeError(unittest.TestCase):
    def test_render_error_names_the_heading(self):
        data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, data, True)
        with mock.patch('frames._encode', side_effect=RuntimeError('Could not write the facecam frame clip: boom')), \
                self.assertRaisesRegex(RuntimeError, '^Could not write the heading clip') as cm:
            headings.render({'hook_style': 'glass'}, 'GRANNY', 'stack', .32, 270, 480, 10, data)
        self.assertIsInstance(cm.exception.__cause__, RuntimeError)


@unittest.skipUnless(FFMPEG, 'needs ffmpeg')
class RealExport(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)
        self.src = self.data / 'src.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=3', '-pix_fmt', 'yuv420p',
                        '-c:v', 'libx264', '-preset', 'ultrafast', str(self.src)], check=True)
        self.base = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '')

    def plan(self, seconds):
        body = {'hook_style': 'glass', 'hook_duration': seconds, 'layout': 'stack', 'top': .32}
        p = styling.plan(body, self.data)
        p.data, p.job, p.hook_text = self.data, 'job', 'GRANNY CHASES ME'
        return p, p.graph(self.base, str(self.src), 1080, 1920, 3.0)

    def png(self, graph, inputs, t, name):
        out = self.data / name
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(self.src), *inputs, '-filter_complex', graph, '-map', '[base]',
                        '-ss', str(t), '-frames:v', '1', str(out)], check=True)
        return np.asarray(Image.open(out).convert('RGB')).astype(int)

    def test_real_export_has_heading(self):
        p, g = self.plan(2)
        self.assertIn('hdlayer', g)
        x, y, w, h = headings.place(p.heading, 'GRANNY CHASES ME', 'stack', .32, 1080, 1920)
        cx, cy = x + w // 2, y + h // 2
        on1, off1 = self.png(g, p.inputs, 1.0, 'on1.png'), self.png(self.base, [], 1.0, 'off1.png')
        on2, off2 = self.png(g, p.inputs, 2.8, 'on2.png'), self.png(self.base, [], 2.8, 'off2.png')
        if os.environ.get('HEADINGS_T4_KEEP'):          # optional: keep the frames to look at
            keep = Path(os.environ['HEADINGS_T4_KEEP'])
            keep.mkdir(parents=True, exist_ok=True)
            for n in ('on1.png', 'on2.png'):
                shutil.copy(self.data / n, keep / n)
        self.assertGreater(np.abs(on1[cy, cx] - off1[cy, cx]).max(), 40)
        self.assertLessEqual(np.abs(on2[y:y + h, x:x + w] - off2[y:y + h, x:x + w]).max(), 2)

        p, g = self.plan(60)
        out = self.data / 'long.mp4'
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(self.src), *p.inputs, '-filter_complex', g, '-map', '[base]',
                            '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(out)],
                               capture_output=True, text=True)
        self.assertLessEqual(float(json.loads(probe.stdout)['format']['duration']), 3.1)

    def test_combined_frame_card_heading_watermark(self):
        wm = self.data / 'wm.png'
        Image.new('RGBA', (64, 64), (255, 0, 0, 255)).save(wm)
        body = {'hook_style': 'glass', 'hook_duration': 2, 'layout': 'stack', 'top': .32, 'frame_style': 'neon',
                'bg_mode': 'color', 'padding': 6, 'radius': 20}
        graph_in = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '', frames.layout_frame(body, 'stack', 1080))

        def build(with_heading):
            b = dict(body) if with_heading else {k: v for k, v in body.items() if k != 'hook_style'}
            p = styling.plan(b, self.data)
            p.data, p.job, p.hook_text, p.watermark = self.data, 'job', 'GRANNY CHASES ME', wm
            return p, p.graph(graph_in, str(self.src), 1080, 1920, 3.0)

        p, g = build(True)
        self.assertIn('hdlayer', g)
        self.assertIn('[wm]', g)
        out = self.data / 'combined.mp4'
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(self.src), *p.inputs, '-filter_complex', g, '-map', '[base]',
                            '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(out)],
                               capture_output=True, text=True)
        self.assertAlmostEqual(float(json.loads(probe.stdout)['format']['duration']), 3.0, delta=0.05)
        # the heading area differs from a render without the heading at 1.0 s
        x, y, w, h = headings.place(p.heading, 'GRANNY CHASES ME', 'stack', .32, 1080, 1920)
        p0, g0 = build(False)
        self.assertNotIn('hdlayer', g0)

        def frame(graph, inputs, name):
            png = self.data / name
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(self.src), *inputs, '-filter_complex', graph, '-map', '[base]',
                            '-ss', '1.0', '-frames:v', '1', str(png)], check=True)
            return np.asarray(Image.open(png).convert('RGB')).astype(int)

        on, off = frame(g, p.inputs, 'c_on.png'), frame(g0, p0.inputs, 'c_off.png')
        self.assertGreater(np.abs(on[y:y + h, x:x + w] - off[y:y + h, x:x + w]).max(), 40)


if __name__ == '__main__':
    unittest.main()
