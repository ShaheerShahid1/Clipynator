"""Hype in the export, part 2: Enhance, punch zoom and shake (zoompan), motion blur, colour flashes, the emoji and
speed-line overlays and the ending card."""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames
import hype
import hype_fx
import hype_sounds
import styling
from export_capture import CAM, GAME, GOLDEN_BODIES, ID, capture

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

PLAIN = GOLDEN_BODIES['plain']
EMOJI_FONT = frames.EMOJI.exists()


def cue(kind, at, **extra):
    return {**hype.cue({'kind': kind, 'at': at, **extra}), 'auto': False}


ALL_KINDS = [cue('zoom', 1.0, focus='face'), cue('shake', 2.2), cue('flash', 3.5), cue('speed', 4.0), cue('emoji', 4.8, emoji='🔥'),
             cue('flash', 5.6, color='#FFE600')]


_BASICS = None


def basics_dir():
    """One temp data dir with the generated basics, made once and copied into each test's data dir."""
    global _BASICS
    if _BASICS is None:
        _BASICS = Path(tempfile.mkdtemp())
        hype_sounds.ensure_basics(_BASICS)
    return _BASICS


def tearDownModule():
    if _BASICS is not None:
        shutil.rmtree(_BASICS, True)


def fake_usable(p):
    return Path(p).is_file() and Path(p).stat().st_size > 1000


# ---------- FFmpeg expressions evaluated in Python (the same functions FFmpeg's eval offers)
_FUNCS = {'gte': lambda a, b: float(a >= b), 'lt': lambda a, b: float(a < b), 'lte': lambda a, b: float(a <= b),
          'gt': lambda a, b: float(a > b), 'sin': math.sin, 'cos': math.cos, 'max': max, 'min': min,
          'clip': lambda x, lo, hi: min(max(x, lo), hi), '_if': lambda c, a, b: a if c else b, 'PI': math.pi}


def ev(expr, **names):
    return eval(re.sub(r'\bif\(', '_if(', expr), {'__builtins__': {}}, {**_FUNCS, **names})    # noqa: S307 - test-only


class Expressions(unittest.TestCase):
    CUES = [cue('zoom', 1.0), cue('shake', 1.5), {**cue('zoom', 3.0, focus='face'), 'dur': .3}, cue('shake', 5.0),
            cue('shake', 5.2), cue('flash', 2.0), cue('emoji', 4.0)]

    def test_enhance(self):
        self.assertEqual(hype_fx.enhance_filter(1080), 'eq=saturation=1.15:contrast=1.06,unsharp=5:5:0.6:5:5:0.0')
        self.assertEqual(hype_fx.enhance_filter(720), 'eq=saturation=1.15:contrast=1.06,unsharp=5:5:0.6:5:5:0.0,hqdn3d=1.5:1.5:6:6')
        self.assertEqual(hype_fx.enhance_filter(480), hype_fx.enhance_filter(720))
        self.assertEqual(hype_fx.enhance_filter(1080, cpu=True), 'eq=saturation=1.15:contrast=1.06,unsharp=3:3:0.5:3:3:0.0')   # R9
        self.assertEqual(hype_fx.enhance_filter(720, cpu=True), 'eq=saturation=1.15:contrast=1.06,unsharp=3:3:0.5:3:3:0.0,hqdn3d=1.5:1.5:6:6')

    def test_expressions_match_the_maths(self):
        W, H, focus = 1080, 1920, (540.0, 307.0)
        z, x, y = hype_fx.zoom_expr(self.CUES), hype_fx.x_expr(self.CUES, focus), hype_fx.y_expr(self.CUES, focus)
        self.assertNotIn('between', z + x + y)
        for fps in (30, 60, 24):
            for n in range(0, 7 * fps):
                t = n * (1 / fps)                          # FFmpeg's frame time (pts * time base), a hair off n / fps
                ref = n / fps
                zoom = ev(z, it=t)
                self.assertAlmostEqual(zoom, hype_fx.zoom_value(self.CUES, ref), delta=1e-6, msg=(fps, n))
                wx, wy, wz = hype_fx.window(self.CUES, ref, W, H, focus)
                self.assertAlmostEqual(wz, zoom, delta=1e-6)
                self.assertAlmostEqual(ev(x, it=t, zoom=zoom, iw=W, ih=H), wx, delta=1e-6, msg=(fps, n))
                self.assertAlmostEqual(ev(y, it=t, zoom=zoom, iw=W, ih=H), wy, delta=1e-6, msg=(fps, n))

    def test_window(self):
        W, H = 1080, 1920
        self.assertEqual(hype_fx.window([], 1.0, W, H, None), (0.0, 0.0, 1.0))
        x, y, z = hype_fx.window([cue('zoom', 1.0)], 1.5, W, H, (540, 300))       # middle focus: the frame centre stays put
        self.assertAlmostEqual(z, 1.18)
        self.assertAlmostEqual(x, W / 2 - W / 2 / 1.18)
        self.assertAlmostEqual(y, H / 2 - H / 2 / 1.18)
        x, y, z = hype_fx.window([cue('zoom', 1.0, focus='face')], 1.5, W, H, (540, 300))   # the face stays put
        self.assertAlmostEqual(y, 300 - 300 / 1.18)
        x, y, z = hype_fx.window([cue('zoom', 1.0, focus='face')], 1.5, W, H, None)           # no cam: the centre
        self.assertAlmostEqual(y, H / 2 - H / 2 / 1.18)
        x, y, z = hype_fx.window([cue('shake', 1.0), cue('shake', 1.0)], 1.0 + 1 / 56, W, H, None)   # two shakes add up ...
        self.assertAlmostEqual(x, W - W / 1.06)                                                       # ... clamped into the frame
        x, y, z = hype_fx.window([cue('shake', 1.0)], 1.0 + 1 / 56, W, H, None)
        self.assertAlmostEqual(x, W / 2 - W / 2 / 1.06 + 27 * (1 - (1 / 56) / .4))

    def test_no_zoom_cues(self):
        self.assertEqual(hype_fx.zoom_expr([cue('flash', 1.0)]), '1')


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        if FFMPEG:
            shutil.copytree(basics_dir() / 'sounds', self.d / 'sounds')

    def capture(self, body, job='g', loud=None, fake_layers=True, **kw):
        loud = np.full(60, -30.) if loud is None else loud
        patches = [mock.patch.object(hype, 'read_loudness', lambda *a, **k: loud), mock.patch.object(hype_sounds, 'usable', fake_usable)]
        if fake_layers:
            patches += [mock.patch.object(hype_fx, 'render_emoji', lambda emoji, size, fps, data: str(Path(data) / f'emoji{size}.mov')),
                        mock.patch.object(hype_fx, 'render_speed', lambda W, H, fps, v, data: str(Path(data) / f'speed{v}.mov')),
                        mock.patch.object(hype_fx, 'render_card', lambda text, emoji, W, H, data: str(Path(data) / 'card.png')),
                        mock.patch.object(hype_fx, 'render_burst', lambda emoji, size, fps, data: str(Path(data) / f'burst{size}.mov'))]
        for p in patches:
            p.start()
        try:
            return capture(body, self.d, job, **kw)
        finally:
            for p in reversed(patches):
                p.stop()

    @staticmethod
    def fc(got):
        if 'fc_script' in got:
            return got['fc_script']
        return got['cmd'][got['cmd'].index('-filter_complex') + 1]


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for the generated basics')
class Graph(Base):
    def body(self, **extra):
        return {**PLAIN, 'hype': True, 'hype_cues': ALL_KINDS, 'hype_span': 6.0, 'hype_end': {'text': ''}, **extra}

    def test_graph_order(self):
        fc = self.fc(self.capture(self.body(), encoder='h264_nvenc'))
        end = fc.index('[base]ass=')
        at = fc.index('[hybase]fps=30:start_time=0,eq=saturation=1.15:contrast=1.06,unsharp=5:5:0.6:5:5:0.0')
        for part in ('segment=', 'zoompan', 'tmix=frames=3', 'concat=', 'drawbox', 'overlay'):
            at = fc.index(part, at)
            self.assertLess(at, end, part)
        self.assertIn(",zoompan=z='", fc)
        self.assertIn(':d=1:s=1080x1920:fps=30', fc)
        self.assertEqual(fc.count('zoompan'), 2)                       # the zoom at 1.0 and the shake at 2.2, nothing between
        self.assertIn('segment=frames=30|57|66|78[', fc)               # zoom: frames 30..56 (1.0 s + .87 s at 30 fps), shake 66..77
        self.assertIn('[hvs1]null,zoompan', fc)
        self.assertIn('[hvs3]null,zoompan', fc)
        self.assertIn('[hvs2]null,setpts=PTS-STARTPTS[hvc2]', fc)
        self.assertIn('setpts=PTS-STARTPTS,tmix=frames=3,rgbashift=rh=-10:bh=10:edge=smear,gblur=sigma=1.6[', fc)    # RGB split + blur
        self.assertEqual(fc.count('tmix'), 1)
        self.assertNotIn('between(', fc[fc.index('[hybase]'):])
        self.assertIn('drawbox=x=0:y=0:w=iw:h=ih:color=0xFFFFFF@0.45:t=fill', fc)
        self.assertIn('drawbox=x=0:y=0:w=iw:h=ih:color=0xFFE600@0.45:t=fill', fc)
        self.assertNotIn('hqdn3d', fc)
        size = round(.2 * 1080)
        x, y, _ = hype_fx.emoji_box(1450, 1080, 1920, 0)
        pad = hype_fx.emoji_pad(size)
        self.assertIn(f'overlay={x - pad}:{y - pad}:eof_action=pass', fc)
        self.assertIn('setpts=PTS-STARTPTS+4.800/TB', fc)
        self.assertIn('setpts=PTS-STARTPTS+4.000/TB', fc)
        self.assertIn('overlay=0:0:eof_action=pass', fc)
        self.assertNotIn('tpad', fc)                                   # no ending line: no card
        self.assertTrue(re.search(r'\[base\]ass=', fc))
        fc = self.fc(self.capture(self.body(), job='lo', meta={'w': 1280, 'h': 720, 'duration': 10.0}, encoder='h264_nvenc'))
        self.assertIn('unsharp=5:5:0.6:5:5:0.0,hqdn3d=1.5:1.5:6:6', fc)
        fc = self.fc(self.capture(self.body(), job='cpu'))             # ruling R9: libx264 gets the lighter sharpen
        self.assertIn('[hybase]fps=30:start_time=0,eq=saturation=1.15:contrast=1.06,unsharp=3:3:0.5:3:3:0.0[', fc)
        self.assertNotIn('unsharp=5:5', fc)

    def test_labels_unique(self):
        cues = ALL_KINDS + [{**cue('shake', 1.5), 'sound': 'basic/boom.wav'}, {**cue('zoom', 3.0), 'sound': 'basic/whoosh.wav'}]
        got = self.capture(self.body(hype_cues=cues, hype_end={'text': 'GG', 'emoji': ''}))
        fc, cmd = self.fc(got), got['cmd']
        self.assertIn('[hype_mix]', fc)
        self.assertIn('concat=', fc)
        mapped = [cmd[i + 1] for i, a in enumerate(cmd) if a == '-map']
        for label, count in Counter(re.findall(r'\[([A-Za-z_]\w*)\]', fc + ''.join(mapped))).items():
            if label != 'base':
                self.assertEqual(count, 2, label)                  # made once, used once: no clash with the audio labels

    def test_effects_only_where_cued(self):
        fc = self.fc(self.capture(self.body(hype_cues=[cue('flash', 2.0)])))
        self.assertIn('eq=saturation=1.15', fc)
        self.assertNotIn('zoompan', fc)
        self.assertNotIn('tmix', fc)
        self.assertIn('drawbox', fc)
        fc = self.fc(self.capture(self.body(hype_cues=[cue('zoom', 2.0)]), job='z'))
        self.assertIn('zoompan', fc)
        self.assertNotIn('tmix', fc)

    def test_watermark_not_zoomed(self):
        Image.new('RGBA', (64, 64), (255, 0, 0, 255)).save(styling.asset_dir(self.d) / 'wm1.png')
        fc = self.fc(self.capture(self.body(watermark_image='wm1')))
        self.assertLess(fc.index('zoompan'), fc.index('[base][wm]overlay'))

    def test_off_has_no_hype_video(self):
        fc = self.fc(self.capture({**PLAIN, 'hype': False, 'hype_cues': ALL_KINDS, 'hype_span': 6.0}))
        for part in ('eq=saturation=1.15', 'zoompan', 'tmix', 'hybase', 'tpad'):
            self.assertNotIn(part, fc)

    def test_end_card_graph(self):
        got = self.capture(self.body(hype_end={'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'}))
        fc, cmd = self.fc(got), got['cmd']
        self.assertIn('[hyend]format=yuv420p,tpad=stop_mode=clone:stop_duration=1.200,segment=timestamps=6.000[hyea][hyeb]', fc)
        self.assertIn("[hyeb]setpts=PTS-STARTPTS,zoompan=z='1+0.06*on/36':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30,"
                      "gblur=sigma=5,lutyuv=y='val*0.55':u='128+(val-128)*0.5':v='128+(val-128)*0.5'[hyeb2]", fc)   # frozen: zoom, blur, dim
        self.assertIn('[hyea][hyeb2]concat=n=2:v=1:a=0[hyendd]', fc)
        self.assertRegex(fc, r"\[hyendd\]\[hyburst\]overlay=\d+:\d+:eof_action=pass:enable='gte\(t,6\.000\)'\[hyendb\]")   # the burst
        self.assertIn("[hyendb][hycard]overlay=0:0:enable='gte(t,6.000)':eof_action=pass[base]", fc)
        self.assertLess(fc.index('tpad'), fc.index('[base]ass='))
        self.assertEqual(cmd[cmd.index('-c:a') - 1], '7.2')                                       # output -t
        self.assertIn('apad=whole_dur=7.200', fc)
        card = str(self.d / 'card.png').replace(str(self.d), '<DATA>').replace('\\', '/')
        i = [a.replace('\\', '/') for a in cmd].index(card)
        self.assertEqual(cmd[i - 7:i], ['-loop', '1', '-framerate', '30', '-t', '1.200', '-i'])      # read for the card only ...
        self.assertRegex(fc, r'\[\d+:v\]format=rgba,setpts=PTS-STARTPTS\+6\.000/TB,fade=t=in:st=6\.000:d=0\.15:alpha=1\[hycard\]')
        with mock.patch.object(hype_fx, 'card_image', lambda *a: None):                           # undrawable line: no card
            got = self.capture(self.body(hype_cues=[cue('flash', 2.0)], hype_end={'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'}),
                               job='n', fake_layers=False)
        self.assertNotIn('tpad', self.fc(got))
        self.assertEqual(got['cmd'][got['cmd'].index('-c:a') - 1], '6.0')
        got = self.capture(self.body(hype_end={'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'}, fade_inout=True), job='f')
        self.assertIn('fade=t=out:st=6.90:d=0.3', self.fc(got))

    def test_loop_end_has_no_card(self):
        got = self.capture(self.body(hype_end={'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'}, loop_end=True))
        self.assertNotIn('tpad=stop_mode=clone:stop_duration=1.200', self.fc(got))
        self.assertEqual(got['cmd'][got['cmd'].index('-c:a') - 1], '6.0')

    def test_missing_emoji_font_skips_the_cue(self):
        with mock.patch.object(hype_fx, 'render_emoji', lambda *a: None):
            fc = self.fc(self.capture(self.body(hype_cues=[cue('emoji', 2.0)]), fake_layers=False))
        self.assertNotIn('hyl', fc)


# ---------- real exports
def make_source(path, w, h, seconds, fps=30):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=s={w}x{h}:r={fps}:d={seconds}', '-f', 'lavfi',
                    '-i', f'sine=f=220:d={seconds},volume=0.05', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', '-c:a', 'aac',
                    '-shortest', str(path)], check=True)


def frame_at(path, t):
    """The RGB frame shown at t s (H x W x 3 uint8)."""
    meta = probe(path)
    w, h = meta['w'], meta['h']
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-i', str(path), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt',
                          'rgb24', 'pipe:1'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8)[:w * h * 3].reshape(h, w, 3)


def probe(path):
    out = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
                                    capture_output=True, text=True, check=True).stdout)
    video = next(s for s in out['streams'] if s['codec_type'] == 'video')
    audio = next((s for s in out['streams'] if s['codec_type'] == 'audio'), None)
    return {'w': int(video['width']), 'h': int(video['height']), 'duration': float(out['format']['duration']),
            'audio': float(audio['duration']) if audio else 0.0, 'video': float(video.get('duration') or 0),
            'frames': int(video.get('nb_frames') or 0)}


def luma(rgb):
    return rgb.astype(np.float64) @ np.array([.299, .587, .114])


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for a real export')
class Real(Base):
    def body(self, seconds, **extra):
        return {'id': ID, 'start': 0, 'end': seconds, 'layout': 'stack', 'cam': CAM, 'game': GAME, 'hype': True, **extra}

    def test_real_zoom_and_flash(self):
        make_source(self.d / (ID + '.mp4'), 1080, 1920, 4)
        body = self.body(4, layout='fill', hype_cues=[cue('zoom', 1.0, focus='middle'), cue('flash', 2.5)], hype_span=4.0,
                         hype_end={'text': ''})
        on = self.capture(body, 'on', real=True, fake_layers=False)
        ref = self.capture({**body, 'hype_cues': []}, 'ref', real=True, fake_layers=False)
        self.assertIn('zoompan', self.fc(on))
        self.assertIn('eq=saturation=1.15', self.fc(ref))
        got, plain = frame_at(on['out'], 1.5), frame_at(ref['out'], 1.5)      # u = .5: held at 1.18 about the centre
        H, W = plain.shape[:2]
        w, h = W / 1.18, H / 1.18
        crop = Image.fromarray(plain).crop((round(W / 2 - w / 2), round(H / 2 - h / 2), round(W / 2 + w / 2), round(H / 2 + h / 2)))
        zoomed = np.asarray(crop.resize((W, H), Image.BICUBIC), np.float64)
        self.assertLess(np.abs(got - zoomed).mean(), 12)                   # RGB mean abs diff (testsrc2's flat bars: luma
        self.assertGreater(np.abs(got.astype(np.float64) - plain).mean(), 20)   # alone differs by only ~15)
        flash, before = luma(frame_at(on['out'], 2.55)).mean(), luma(frame_at(ref['out'], 2.55)).mean()
        self.assertGreater(flash, before + 30)
        self.assertLess(abs(luma(frame_at(on['out'], 3.5)).mean() - luma(frame_at(ref['out'], 3.5)).mean()), 2)   # flash over

    def test_shake_to_the_end_real(self):
        """A shake that runs to the clip's last frame (motion blur's last piece is empty) and one from 0 s: no frame lost."""
        make_source(self.d / (ID + '.mp4'), 1080, 1920, 2)
        got = self.capture(self.body(2, layout='fill', hype_cues=[cue('shake', 0.0), cue('shake', 1.6)], hype_span=2.0,
                                     hype_end={'text': ''}), real=True, fake_layers=False)
        self.assertIn('tmix=frames=3', self.fc(got))
        meta = probe(got['out'])
        self.assertAlmostEqual(meta['duration'], 2.0, delta=.05)
        self.assertEqual(meta['frames'], 60)

    def test_end_card_real(self):
        make_source(self.d / (ID + '.mp4'), 1080, 1920, 3)
        got = self.capture(self.body(3, layout='fill', hype_cues=[], hype_span=3.0,
                                     hype_end={'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'}), real=True, fake_layers=False)
        meta = probe(got['out'])
        self.assertAlmostEqual(meta['duration'], 4.2, delta=.05)
        self.assertGreaterEqual(meta['audio'], 4.1)
        self.assertEqual(meta['frames'], 126)                                      # 3 s + 1.2 s at 30 fps, none lost
        live, card = frame_at(got['out'], 2.9), frame_at(got['out'], 3.6)
        self.assertLess(luma(card[:300]).mean(), .7 * luma(live[:300]).mean())
        text = card[700:1030, 60:1020].astype(int)
        self.assertGreater(int(((text[..., 1] > 200) & (text[..., 0] < 150)).sum()), 500)   # the green line is on the card

    def test_short_clip_and_loop_end(self):
        make_source(self.d / (ID + '.mp4'), 1920, 1080, 3)
        loud = np.full(30, -30.)
        loud[[12, 24]] = -10.                                      # two peaks: a shake and a zoom that would run past 3 s
        words = [{'start': .7, 'end': 1.1, 'text': 'lol'}, {'start': 1.3, 'end': 1.8, 'text': 'hahaha'}]   # funny: an ending line
        got = self.capture(self.body(3, hype_level='max', words=words), real=True, fake_layers=False, loud=loud)
        cues = got['settings']['hype_cues']
        self.assertTrue(cues)
        self.assertTrue(all(c['at'] + c['dur'] <= 3 + 1e-9 for c in cues), cues)
        self.assertTrue(got['settings']['hype_end']['text'])
        self.assertAlmostEqual(probe(got['out'])['duration'], 4.2, delta=.05)
        got = self.capture(self.body(3, hype_level='max', words=words, loop_end=True), 'loop', real=True, fake_layers=False, loud=loud)
        self.assertTrue(got['settings']['hype_end']['text'])
        self.assertAlmostEqual(probe(got['out'])['duration'], 3.0, delta=.05)
        self.assertNotIn('tpad=stop_mode=clone:stop_duration=1.200', self.fc(got))

    def test_combined_real(self):
        make_source(self.d / (ID + '.mp4'), 1920, 1080, 3)
        hype_parts = dict(hype_cues=[cue('zoom', .7, focus='face'), cue('emoji', 1.8, emoji='😂')], hype_span=3.0,
                          hype_end={'text': 'GG NO RE', 'emoji': '🔥'})
        cases = {'frame_heading': dict(frame_style='neon', hook='GRANNY CHASES ME', hook_style='glass'),
                 'template': dict(template='x_dark', hook='GRANNY CHASES ME'),
                 'landscape60': dict(layout='blur', aspect='landscape', fps=60)}
        for name, extra in cases.items():
            with self.subTest(name):
                got = self.capture(self.body(3, **hype_parts, **extra), name, real=True, fake_layers=False)
                meta = probe(got['out'])
                self.assertAlmostEqual(meta['duration'], 4.2, delta=.06)
                if name == 'landscape60':
                    self.assertEqual((meta['w'], meta['h']), (1920, 1080))
                self.assertIn('zoompan', self.fc(got))
                if EMOJI_FONT:
                    self.assertIn('[hyl', self.fc(got))
                else:                                                  # no emoji font: the emoji cue is skipped
                    self.assertNotIn('[hyl', self.fc(got))

    def test_start_not_frame_aligned(self):
        """zoompan numbers its frames itself: the chain is made CFR from 0 s first, so a zoom changes neither the start nor
        the frame count, and its frames sit where the flash / overlay / sound clock (t from 0) puts them."""
        make_source(self.d / (ID + '.mp4'), 1080, 1920, 5)
        body = dict(id=ID, start=1.345, end=3.845, layout='fill', cam=CAM, game=GAME, hype=True, hype_span=2.5,
                    hype_end={'text': ''})
        flash = self.capture({**body, 'hype_cues': [cue('flash', 1.0)]}, 'flash', real=True, fake_layers=False)
        zoom = self.capture({**body, 'hype_cues': [cue('zoom', 1.0)]}, 'zoom', real=True, fake_layers=False)
        both = self.capture({**body, 'hype_cues': [cue('zoom', 1.0), cue('flash', 1.0)]}, 'both', real=True, fake_layers=False)
        starts = [self.video_start(g['out']) for g in (flash, zoom, both)]
        self.assertEqual(starts[0], starts[1])
        self.assertEqual(starts[0], starts[2])
        self.assertEqual(probe(flash['out'])['frames'], probe(zoom['out'])['frames'])
        self.assertEqual(probe(zoom['out'])['frames'], probe(both['out'])['frames'])
        # zoom and flash start on the same frame: 1 frame before it neither, on it both (the flash brightens the zoomed frame)
        before, on = luma(frame_at(zoom["out"], .95)), luma(frame_at(zoom["out"], 1.0))     # frames 29 and 30
        self.assertLess(np.abs(before - luma(frame_at(flash["out"], .95))).mean(), 3)
        self.assertGreater(luma(frame_at(both['out'], 1.0)).mean(), on.mean() + 30)
        self.assertLess(luma(frame_at(both["out"], .95)).mean(), before.mean() + 3)

    @staticmethod
    def video_start(path):
        out = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=start_time', '-of',
                                         'json', str(path)], capture_output=True, text=True, check=True).stdout)
        return out['streams'][0]['start_time']

    def test_card_hides_ass(self):
        """With the ending card on, nothing from the captions pass (template chrome, credit line) is drawn over it."""
        make_source(self.d / (ID + '.mp4'), 1920, 1080, 3)
        got = self.capture(self.body(3, template='x_dark', hook='GRANNY CHASES ME', credit='@streamer on twitch', hype_cues=[],
                                     hype_span=3.0, hype_end={'text': 'GG NO RE', 'emoji': ''}), real=True, fake_layers=False)
        live, card = luma(frame_at(got['out'], 2.7)), luma(frame_at(got['out'], 3.7))
        self.assertGreater(int((live[:520] > 200).sum()), 800)                  # the credit line and the post's white text (1310) ...
        self.assertEqual(int((card[:520] > 200).sum()), 0)                      # ... gone over the dimmed card
        ass = (self.d / 'g.ass').read_text(encoding='utf-8')
        ends = [hype_fx._seconds(line.split(',')[2]) for line in ass.splitlines() if line.startswith('Dialogue:')]
        self.assertTrue(ends)
        self.assertLessEqual(max(ends), 3.0)


class ClampAss(unittest.TestCase):
    def test_clamp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        p = d / 'x.ass'
        lines = ['[Script Info]', 'Title: x', '[Events]', 'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text',
                 'Dialogue: 0,0:00:00.50,0:00:01.00,Main,,0,0,0,,keep, with commas',
                 'Dialogue: 3,0:00:00.00,9:59:59.00,Main,,0,0,0,,credit',
                 'Dialogue: 4,0:00:05.50,0:00:07.00,Main,,0,0,0,,outro',
                 'Dialogue: 4,0:00:06.00,0:00:07.00,Main,,0,0,0,,after']
        p.write_bytes(b'\xef\xbb\xbf' + '\r\n'.join(lines).encode('utf-8') + b'\r\n')
        hype_fx.clamp_ass(p, 6.0)
        raw = p.read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        out = raw[3:].decode('utf-8').split('\r\n')
        self.assertIn('Dialogue: 0,0:00:00.50,0:00:01.00,Main,,0,0,0,,keep, with commas', out)
        self.assertIn('Dialogue: 3,0:00:00.00,0:00:06.00,Main,,0,0,0,,credit', out)
        self.assertIn('Dialogue: 4,0:00:05.50,0:00:06.00,Main,,0,0,0,,outro', out)
        self.assertNotIn('after', ''.join(out))
        self.assertEqual(out[:4], lines[:4])


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for the generated basics')
class LongCommand(Base):
    def long_data(self):
        self.d = self.d / ('long_data_folder_' * 9)[:150]                  # a deep DATA folder: every input path is long
        self.d.mkdir(parents=True)
        shutil.copytree(basics_dir() / 'sounds', self.d / 'sounds')

    def sixty(self):
        kinds = ('emoji', 'speed', 'zoom', 'shake', 'flash', 'emoji')
        return [cue(kinds[i % 6], round(1.0 + i * 1.2, 2), **({'focus': 'face'} if kinds[i % 6] == 'zoom' else {}),
                    sound='basic/boom.wav') for i in range(60)]

    def test_sixty_cues(self):
        import app
        self.long_data()
        body = dict(id=ID, start=0, end=75, layout='stack', cam=CAM, game=GAME, hype=True, hype_cues=self.sixty(), hype_span=75.0,
                    hype_end={'text': 'GG NO RE', 'emoji': '🔥'})
        meta = {'w': 1920, 'h': 1080, 'duration': 100.0}
        got = self.capture(body, meta=meta)
        cmd = [a.replace('<DATA>', str(self.d)) for a in got['cmd']]
        length = len(subprocess.list2cmdline(cmd))
        self.assertLess(length, 32767 - 200)
        script = '-filter_complex_script' in got['cmd']
        inline = length + (len(got['fc_script']) if script else 0)        # what the command would be with the graph inline
        self.assertEqual(script, inline > app.CMD_LIMIT, inline)           # a file exactly when inline is over the limit
        self.assertGreater(inline, 20000)                                  # (60 cues and long paths: a big command either way)
        with mock.patch.object(app, 'CMD_LIMIT', 1000):                 # forced: the graph goes in a file, and the file is removed
            got = self.capture(body, 'forced', meta=meta)
        self.assertIn('-filter_complex_script', got['cmd'])
        self.assertIn("zoompan=z='", got['fc_script'])
        self.assertFalse((self.d / 'forced.fc.txt').exists())

    def test_script_runs(self):
        import app
        make_source(self.d / (ID + '.mp4'), 1080, 1920, 2)
        body = dict(id=ID, start=0, end=2, layout='fill', cam=CAM, game=GAME, hype=True, hype_cues=[cue('zoom', .5)], hype_span=2.0,
                    hype_end={'text': 'GG NO RE', 'emoji': ''}, captions=True, words=[{'start': .1, 'end': .6, 'text': 'hello'}])
        with mock.patch.object(app, 'CMD_LIMIT', 1000):
            got = self.capture(body, real=True, fake_layers=False)
        self.assertIn('-filter_complex_script', got['cmd'])
        self.assertAlmostEqual(probe(got['out'])['duration'], 3.2, delta=.05)


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for the generated basics')
class Geometry(Base):
    def test_template_caption_and_focus(self):
        body = {**PLAIN, 'hype': True, 'template': 'x_dark', 'hook': 'GRANNY CHASES ME', 'hype_span': 6.0, 'hype_end': {'text': ''},
                'hype_cues': [cue('emoji', 2.0, emoji='😂'), cue('zoom', 3.5, focus='face')]}
        fc = self.fc(self.capture(body))
        p = styling.plan(body, self.d)
        p.s, p.width, p.height = 1.0, 1080, 1920
        tg = p._template_geometry(1080, 1920)
        x, y, size = hype_fx.emoji_box(tg['caption_y'], 1080, 1920, 0)
        pad = hype_fx.emoji_pad(size)
        self.assertIn(f'[hyl0]overlay={x - pad}:{y - pad}:', fc)
        cx, cy, cw, ch = tg['clip']
        self.assertIn(f'if(gte(it,3.499999)*lt(it,4.369999),{hype_fx._n(cy + ch / 2)},ih/2)', fc)    # the clip box's centre

    def test_focus_in_a_padded_card(self):
        body = {**PLAIN, 'hype': True, 'bg_mode': 'color', 'padding': 10, 'hype_span': 6.0, 'hype_end': {'text': ''},
                'hype_cues': [cue('zoom', 3.5, focus='face')]}
        fc = self.fc(self.capture(body))
        pad = int(1080 * 10 / 100) // 2 * 2
        iw = (1080 - 2 * pad) // 2 * 2
        k = min(iw / 1080, max(64, int(round(1920 * iw / 1080))) // 2 * 2 / 1920)
        cam_h = int(.32 * 1920) // 2 * 2                                      # stack: the cam is the top section
        fy = (1920 - 1920 * k) / 2 + cam_h / 2 * k
        self.assertIn(f',{hype_fx._n(fy)},ih/2)', fc)
        self.assertIn(f',{hype_fx._n(540.0)},iw/2)', fc)


if __name__ == '__main__':
    unittest.main()
