"""Hype in the export, part 1: the plan, cue sounds, the ducked music bed, the loud master and the saved cues."""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hype
import hype_sounds
import mastering
import styling
from export_capture import GOLDEN_BODIES, ID, capture

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

PLAIN = GOLDEN_BODIES['plain']
TODAY = ('highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=10:release=150:makeup=1.5,'
         'loudnorm=I=-14.0:TP=-2.0:LRA=9.0,aresample=48000')
LOUD = ('highpass=f=70,acompressor=threshold=-24dB:ratio=4:attack=5:release=120:makeup=2,'
        'loudnorm=I=-9.0:TP=-1.5:LRA=7.0,aresample=48000')


def cue(kind, at, sound, auto=True):
    return {**hype.cue({'kind': kind, 'at': at, 'sound': sound}), 'auto': auto}


def tone(path, seconds=3.0, freq=330):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'sine=f={freq}:d={seconds}', '-ar', '48000', '-ac', '2',
                    str(path)], check=True)


class Recorder:
    """add_input stand-in: records the arguments and hands out input numbers from 1."""
    def __init__(self):
        self.args = []

    def __call__(self, args):
        self.args.append(list(args))
        return len(self.args)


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


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for the generated basics')
class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        shutil.copytree(basics_dir() / 'sounds', self.d / 'sounds')

    def capture(self, body, job='g', loud=None, **kw):
        loud = np.full(60, -30.) if loud is None else loud
        with mock.patch.object(hype, 'read_loudness', lambda *a, **k: loud), mock.patch.object(hype_sounds, 'usable', fake_usable):
            return capture(body, self.d, job, **kw)

    @staticmethod
    def fc(got):
        return got['cmd'][got['cmd'].index('-filter_complex') + 1]


class PlanAndMaster(Base):
    def test_plan_made_for_hype(self):
        p = styling.plan({'hype': True}, self.d)
        self.assertIsInstance(p, styling.Plan)
        self.assertEqual(p.hype['hype_level'], 'medium')
        self.assertIsNone(p.hype_parts)
        self.assertEqual((p.src_height, p.caption_y), (1080, 1450))
        self.assertEqual((p.layout, p.top, p.out_fps), ('stack', .32, 0))
        self.assertIsNone(styling.plan({'hype': False}, self.d))
        self.assertIsNone(styling.plan({}, self.d))
        self.assertEqual(p.hype_audio(6.0, '[0:a]'), '')        # nothing resolved yet

    def test_master_chain(self):
        self.assertEqual((mastering.LOUD_LUFS, mastering.LOUD_PEAK, mastering.LOUD_LRA), (-9.0, -1.5, 7.0))
        with mock.patch.dict(os.environ, {'NEONCLIPPING_MASTER': '1'}):
            self.assertEqual(mastering.chain(), TODAY)
            self.assertEqual(mastering.chain(loud=False), TODAY)
            self.assertEqual(mastering.chain(loud=True), LOUD)
        with mock.patch.dict(os.environ, {'NEONCLIPPING_MASTER': '0'}):
            self.assertIsNone(mastering.chain())
            self.assertIsNone(mastering.chain(loud=True))


class AudioGraph(Base):
    def cues(self):
        return [cue('zoom', 2.0, 'basic/boom.wav'), cue('whoosh', 4.0, 'basic/whoosh.wav'), cue('shake', 6.0, 'basic/boom.wav')]

    def graph(self, cues=None, **kw):
        rec = Recorder()
        g = hype_sounds.audio_graph(self.cues() if cues is None else cues, 10.0, '[0:a]', True, self.d, rec, **kw)
        return g, rec

    def test_audio_graph(self):
        g, rec = self.graph()
        boom, whoosh = (str(hype_sounds.path_of(self.d, f'basic/{n}.wav')) for n in ('boom', 'whoosh'))
        self.assertEqual(rec.args, [['-i', boom], ['-i', whoosh]])
        self.assertTrue(g.startswith('[0:a]aresample=48000,aformat=channel_layouts=stereo[hyv]'), g)
        self.assertEqual(g.count('asplit=2'), 1)
        self.assertIn('[1:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2', g)
        self.assertIn('[2:a]aresample=48000,aformat=channel_layouts=stereo', g)
        for ms in (2000, 4000, 6000):
            self.assertIn(f'adelay={ms}:all=1', g)
        self.assertIn('atrim=0:1.100,afade=t=out:st=0.950:d=0.15,volume=0.8,adelay=2000:all=1', g)
        self.assertIn('atrim=0:0.500,afade=t=out:st=0.350:d=0.15,volume=0.8,adelay=4000:all=1', g)
        self.assertTrue(g.endswith('amix=inputs=4:duration=first:normalize=0[hype_mix]'), g)
        self.assertNotIn('apad', g)
        self.assertNotIn('sidechaincompress', g)

        g, _ = self.graph(out_duration=11.2)
        self.assertIn('[0:a]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur=11.200[hyv]', g)
        g, rec = self.graph(end_at=10.0, seed='s')
        self.assertIn('adelay=10000:all=1', g)
        self.assertEqual(len(rec.args), 3)                      # the sting/ding is a third input
        self.assertTrue(rec.args[2][1].endswith(('sting.wav', 'ding.wav')), rec.args)
        self.assertTrue(g.endswith('amix=inputs=5:duration=first:normalize=0[hype_mix]'), g)

        music = self.d / 'bed.wav'
        tone(music)
        g, rec = self.graph(music=music)
        self.assertEqual(rec.args[-1], ['-stream_loop', '-1', '-i', str(music)])
        self.assertIn('[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[hyv][hysc]', g)
        self.assertIn('[3:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:10.000,asetpts=PTS-STARTPTS,volume=0.35,'
                      'afade=t=out:st=9.200:d=0.8', g)
        self.assertIn('[hysc]sidechaincompress=threshold=0.06:ratio=2.5:attack=15:release=350', g)
        self.assertTrue(g.endswith('amix=inputs=5:duration=first:normalize=0[hype_mix]'), g)

        self.assertEqual(self.graph(cues=[])[0], '')
        self.assertEqual(self.graph(cues=[cue('zoom', 2.0, None)])[0], '')
        g, rec = self.graph(cues=[], music=music)
        self.assertTrue(g.endswith('amix=inputs=2:duration=first:normalize=0[hype_mix]'), g)

    def test_trim_to_next_sound_and_limit(self):
        long = self.d / 'sounds' / 'basic' / 'long.wav'
        tone(long, 4.0)
        rows = json.loads((self.d / 'sounds' / 'basic' / 'sounds.json').read_text(encoding='utf-8'))
        rows.append({'file': 'long.wav', 'name': 'long', 'seconds': 4.0, 'tags': []})
        (self.d / 'sounds' / 'basic' / 'sounds.json').write_text(json.dumps(rows), encoding='utf-8')
        g, _ = self.graph(cues=[cue('zoom', 1.0, 'basic/long.wav'), cue('zoom', 2.5, 'basic/boom.wav'),
                                cue('zoom', 5.0, 'basic/long.wav'), cue('zoom', 9.0, 'basic/boom.wav')])
        self.assertIn('atrim=0:1.500,afade=t=out:st=1.350:d=0.15,volume=0.8,adelay=1000:all=1', g)   # next sound at 2.5
        self.assertIn('atrim=0:2.500,afade=t=out:st=2.350:d=0.15,volume=0.8,adelay=5000:all=1', g)   # 2.5 s at most

    def test_last_sound_fades_before_the_output_ends(self):
        long = self.d / 'sounds' / 'basic' / 'long.wav'
        tone(long, 4.0)
        rows = json.loads((self.d / 'sounds' / 'basic' / 'sounds.json').read_text(encoding='utf-8'))
        rows.append({'file': 'long.wav', 'name': 'long', 'seconds': 4.0, 'tags': []})
        (self.d / 'sounds' / 'basic' / 'sounds.json').write_text(json.dumps(rows), encoding='utf-8')
        g, _ = self.graph(cues=[cue('zoom', 9.2, 'basic/long.wav')])          # 0.8 s left of a 10 s clip: cut and faded there
        self.assertIn('atrim=0:0.800,afade=t=out:st=0.650:d=0.15,volume=0.8,adelay=9200:all=1', g)
        g, _ = self.graph(cues=[cue('zoom', 9.2, 'basic/long.wav')], out_duration=11.2)      # the card runs on: 2.0 s left
        self.assertIn('atrim=0:2.000,afade=t=out:st=1.850:d=0.15,volume=0.8,adelay=9200:all=1', g)
        g, _ = self.graph(cues=[], out_duration=10.5, end_at=10.0, seed='s')   # the tail sting: only 0.5 s of card left
        self.assertIn('atrim=0:0.500,afade=t=out:st=0.350:d=0.15,volume=0.8,adelay=10000:all=1', g)

    def test_no_source_audio_graph(self):
        g = hype_sounds.audio_graph([cue('zoom', 2.0, 'basic/boom.wav')], 6.0, '[0:a]', False, self.d, Recorder())
        self.assertTrue(g.startswith('anullsrc=r=48000:cl=stereo:d=6.000[hyv]'), g)
        g = hype_sounds.audio_graph([cue('zoom', 2.0, 'basic/boom.wav')], 6.0, '[editor_mix]', False, self.d, Recorder())
        self.assertTrue(g.startswith('[editor_mix]aresample=48000'), g)

    def test_missing_sound_is_silent(self):
        fake = self.d / 'sounds' / 'basic' / 'fake.wav'
        fake.write_text('not a sound at all', encoding='utf-8')
        cues = [cue('zoom', 1.0, 'basic/nope.wav'), cue('shake', 2.5, 'basic/fake.wav'), cue('zoom', 4.0, 'basic/boom.wav')]
        g, rec = self.graph(cues=cues)
        self.assertEqual(rec.args, [['-i', str(hype_sounds.path_of(self.d, 'basic/boom.wav'))]])
        self.assertNotIn('adelay=1000', g)
        self.assertNotIn('adelay=2500', g)
        self.assertTrue(g.endswith('amix=inputs=2:duration=first:normalize=0[hype_mix]'), g)
        self.assertEqual(self.graph(cues=cues[:2])[0], '')
        self.assertEqual(self.graph(cues=[], music=self.d / 'nope.mp3')[0], '')

        got = self.capture({**PLAIN, 'hype': True, 'hype_cues': cues, 'hype_span': 6.0})
        fc = self.fc(got)
        self.assertIn('amix=inputs=2:duration=first:normalize=0[hype_mix]', fc)
        self.assertNotIn('fake.wav', ' '.join(got['cmd']))
        self.assertNotIn('nope.wav', ' '.join(got['cmd']))


class Export(Base):
    def test_no_source_audio(self):
        got = self.capture({**PLAIN, 'hype': True, 'hype_cues': [cue('zoom', 2.0, 'basic/boom.wav', False)], 'hype_span': 6.0,
                            'hype_end': {'text': ''}}, info=(30.0, False))
        self.assertIn('anullsrc=r=48000:cl=stereo:d=6.000', self.fc(got))
        cmd = got['cmd']
        self.assertEqual(cmd[cmd.index('-map', cmd.index('-map') + 1) + 1], '[audio_finish]')
        self.assertIn('[hype_mix]' + LOUD + '[audio_finish]', self.fc(got))

    def test_export_command(self):
        (self.d / 'sounds' / 'music').mkdir()
        tone(self.d / 'sounds' / 'music' / 'bed.wav')               # Auto music: the only track
        loud = np.full(60, -30.)
        loud[25] = -10.                                             # one peak: a shake at 2.5 s
        got = self.capture({**PLAIN, 'hype': True}, loud=loud)
        fc = self.fc(got)
        self.assertIn('[hype_mix]', fc)
        self.assertIn('loudnorm=I=-9.0', fc)
        self.assertIn('sidechaincompress=threshold=0.06:ratio=2.5:attack=15:release=350', fc)
        self.assertNotIn('loudnorm=I=-14.0', fc)
        cues = got['settings']['hype_cues']
        self.assertIsInstance(cues, list)
        self.assertTrue(cues)
        self.assertTrue(all(c['auto'] is True for c in cues))
        self.assertEqual(got['settings']['hype_span'], 6.0)
        self.assertIn('hype_stage', got['settings'])
        self.assertIn('hype_end', got['settings'])

        assets = styling.asset_dir(self.d)
        (assets / 'abc123.mp3').write_bytes(b'x' * 2000)
        got = self.capture({**PLAIN, 'hype': True, 'music': 'abc123'}, job='u', loud=loud)
        fc = self.fc(got)
        self.assertNotIn('sidechaincompress', fc)                   # the uploaded music wins over the Hype bed
        self.assertIn('[hype_mix]', fc)
        self.assertIn(str(Path('assets') / 'abc123.mp3').replace('\\', '/'), ' '.join(got['cmd']).replace('\\', '/'))

    def test_cues_fit_before_the_end(self):
        """Ruling R3: no cue runs into the ending card; shortened when ≥ 0.1 s is left, else dropped (manual ones too)."""
        cues = [cue('zoom', 2.0, None, False), cue('zoom', 5.5, None, False), cue('shake', 5.95, None, False)]
        got = self.capture({**PLAIN, 'hype': True, 'hype_cues': cues, 'hype_span': 6.0})
        saved = got['settings']['hype_cues']
        self.assertEqual([(c['at'], c['dur']) for c in saved], [(2.0, .87), (5.5, .5)])
        parts = hype.resolve(hype.settings({'hype': True, 'hype_cues': cues}), [], np.full(60, -30.), 6.0, seed='s')
        self.assertTrue(all(c['at'] + c['dur'] <= 6.0 + 1e-9 for c in parts['hype_cues']))
        self.assertEqual(hype.fit([cue('flash', 5.9, None)], 6.0), [{**cue('flash', 5.9, None), 'dur': .1}])


@unittest.skipUnless(FFMPEG, 'FFmpeg is needed for a real export')
class RealExport(Base):
    def rms(self, path, a, b):
        pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', '48000', '-f', 's16le', 'pipe:1'],
                             capture_output=True, check=True).stdout
        x = np.frombuffer(pcm, np.int16).astype(np.float64)[int(a * 48000):int(b * 48000)]
        return float(np.sqrt(np.mean(x ** 2)))

    def lufs(self, path):
        return self.loudness(path)[0]

    def loudness(self, path):
        """(integrated LUFS, true peak dBTP) of the file's audio."""
        err = subprocess.run(['ffmpeg', '-v', 'info', '-nostats', '-i', str(path), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                             capture_output=True, text=True).stderr
        return float(re.findall(r'I:\s+(-?[\d.]+) LUFS', err)[-1]), float(re.findall(r'Peak:\s+(-?[\d.]+|-inf) dBFS', err)[-1])

    def test_real_export_audio(self):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=8', '-f', 'lavfi',
                        '-i', 'sine=f=220:d=8,volume=0.03', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest',
                        str(self.d / (ID + '.mp4'))], check=True)
        body = {**PLAIN, 'hype': True, 'hype_cues': [{'kind': 'zoom', 'at': 2.0, 'sound': 'basic/boom.wav', 'auto': False}],
                'hype_span': 6.0, 'hype_end': {'text': ''}}
        with mock.patch.dict(os.environ, {'NEONCLIPPING_MASTER': '1'}):
            on = capture(body, self.d, 'on', real=True)
            off = capture({**body, 'hype': False}, self.d, 'off', real=True)
        self.assertIn('[hype_mix]', on['cmd'][on['cmd'].index('-filter_complex') + 1])
        quiet, hit = self.rms(on['out'], 1.0, 1.4), self.rms(on['out'], 2.0, 2.4)
        self.assertGreater(hit, 4 * quiet)
        (on_lufs, on_peak), off_lufs = self.loudness(on['out']), self.lufs(off['out'])
        self.assertLessEqual(on_peak, -.5)                          # Ruling R4: AAC lifts the -1.5 dBTP master, never past -0.5
        self.assertTrue(-11 <= on_lufs <= -7.5, on_lufs)       # one dense boom over near-silence: the single-pass master lands near -9
        self.assertTrue(-15.5 <= off_lufs <= -12.5, off_lufs)
        self.assertFalse(math.isnan(on_lufs))


class SoundControlsGraph(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        hype_sounds.ensure_basics(self.d)

    def graph(self, cues, **kw):
        n = [0]

        def add(args):
            n[0] += 1
            return n[0]
        return hype_sounds.audio_graph(cues, 10.0, '[0:a]', True, self.d, add, **kw)

    def test_cue_cut_and_volume(self):
        g = self.graph([{'kind': 'zoom', 'at': 2.0, 'sound': 'basic/boom.wav', 'cut': .3, 'vol': 1.5}])
        self.assertIn('atrim=0:0.300,afade=t=out:st=0.150:d=0.15,volume=1.2,adelay=2000:all=1', g)     # .8 x 1.5, cut to .3 s
        g = self.graph([{'kind': 'zoom', 'at': 2.0, 'sound': 'basic/boom.wav', 'cut': .1}])
        self.assertIn('atrim=0:0.100,afade=t=out:st=0.050:d=0.05,volume=0.8', g)                      # the fade fits inside
        g = self.graph([{'kind': 'zoom', 'at': 2.0, 'sound': 'basic/boom.wav', 'vol': 0}])
        self.assertIn('volume=0,adelay=2000', g)                                                        # muted

    def test_music_volume_curve(self):
        music = self.d / 'm.wav'
        shutil.copy(hype_sounds.path_of(self.d, 'basic/boom.wav'), music)
        g = self.graph([], music=music, music_vol=1.5)
        self.assertIn(',volume=0.525,afade', g)                                  # .35 x 1.5
        g = self.graph([], music=music, music_pts=[{'at': 2.0, 'vol': 1.0}, {'at': 4.0, 'vol': 0.0}])
        self.assertIn("volume='0.3500*(if(lt(t,2.000),1.000,if(lt(t,4.000),1.000+(0.000-1.000)*(t-2.000)/2.000,0.000)))':eval=frame", g)
        self.assertLess(g.index("eval=frame"), g.index('sidechaincompress'))                       # shaped before the ducking

    def test_music_start(self):
        music = self.d / 'm.wav'
        shutil.copy(hype_sounds.path_of(self.d, 'basic/boom.wav'), music)
        g = self.graph([], music=music, music_start=12.5)
        self.assertIn('atrim=12.5:22.500,asetpts=PTS-STARTPTS', g)                # 10 s of the track from 12.5 s
        self.assertIn('atrim=0:10.000,asetpts', self.graph([], music=music))

    def test_music_is_audible_under_the_voice(self):
        self.assertEqual(hype_sounds.MUSIC_VOLUME, .35)            # measured: the bed ends ~10 dB under a -12 LUFS voice (was 22)
        self.assertIn('ratio=2.5', hype_sounds.DUCK)

    def test_expression_matches_the_points(self):
        pts = [{'at': 1.0, 'vol': .5}, {'at': 3.0, 'vol': 1.5}, {'at': 5.0, 'vol': 0}]
        expr = hype_sounds.music_volume_expr(pts, 1.0)
        f = lambda t: eval(re.sub(r'if\(', '_if(', expr.replace('lt(', '_lt(')), {'__builtins__': {}},   # noqa: S307 - test only
                           {'_if': lambda c, a, b: a if c else b, '_lt': lambda a, b: a < b, 't': t})
        for t, want in ((0, .5), (1, .5), (2, 1.0), (3, 1.5), (4, .75), (5, 0), (9, 0)):
            self.assertAlmostEqual(f(t), want, places=6)
        self.assertEqual(hype_sounds.music_volume_expr([], .1), '0.1000')


if __name__ == '__main__':
    unittest.main()
