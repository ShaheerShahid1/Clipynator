"""Hype sound library: meme-pack tags, FFmpeg-generated basics, music folder, picking and the two endpoints."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hype
import hype_sounds

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

FAMOUS = {'01-windows-error', '02-microsoft-windows-startup', '10-distorted-windows-startup', '09-gta-5-wasted',
          '20-mario-kart-start', '07-taco-bell', '08-a-few-moments-later', '17-2-hours-later', '25-inception-horns',
          '13-heavenly-music', '15-just-do-it', '12-oh-my-god-ninja', '16-hey-that-s-pretty-good', '21-easy',
          '28-falcon-punch', '18-dolphins', '32-titanic-flute-fail'}
GENERIC = {'03-goat-scream': ['laugh', 'shock'], '04-who-are-you': ['shock'], '05-fbi-open-up': ['impact', 'shock'],
           '06-dramatic-fart': ['laugh'], '11-no-god-please-no': ['shock'], '14-dramatic-sound': ['sting', 'shock'],
           '19-drum-roll': ['riser'], '22-explosion': ['boom', 'impact'], '23-hey-what-happened': ['shock'],
           '24-crowd-laughing': ['laugh'], '26-rubber-duck': ['pop', 'laugh'], '27-cartoon-running': ['whoosh'],
           '29-crickets': ['awkward'], '30-distortion': ['impact', 'boom'], '31-shots-fired': ['impact']}


def tone(path, seconds=.3):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', f'sine=f=440:d={seconds}', '-ar', '48000', str(path)], check=True)


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                          '-show_entries', 'stream=sample_rate,channels,codec_name:format=duration',
                          '-of', 'json', str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    stream = data['streams'][0]
    return int(stream['sample_rate']), stream['channels'], stream['codec_name'], float(data['format']['duration'])


def peak_db(path):
    err = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(path), '-af', 'volumedetect', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    return float(re.search(r'max_volume: (-?[\d.]+) dB', err).group(1))


class Temp(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)


class Mapping(unittest.TestCase):
    def test_meme_mapping(self):
        self.assertEqual(len(hype_sounds.MEME), 32)
        self.assertEqual({k for k, v in hype_sounds.MEME.items() if v[1]}, {n + '.wav' for n in FAMOUS})
        for name, tags in GENERIC.items():
            self.assertEqual(list(hype_sounds.MEME[name + '.wav'][0]), tags, name)
            self.assertFalse(hype_sounds.MEME[name + '.wav'][1])
        allowed = {'fail', 'sting', 'riser', 'boom', 'impact', 'wholesome', 'hype', 'shock', 'laugh', 'transition'}
        for name in FAMOUS:
            tags = hype_sounds.MEME[name + '.wav'][0]
            self.assertTrue(tags and set(tags) <= allowed, name)


@unittest.skipUnless(FFMPEG, 'ffmpeg not available')
class Library(Temp):
    def test_basics_generated(self):
        paths = hype_sounds.ensure_basics(self.d)
        self.assertEqual({p.stem for p in paths}, set(hype_sounds.BASICS))
        before = {}
        for name, seconds in hype_sounds.BASICS.items():
            p = hype_sounds.sounds_dir(self.d) / 'basic' / f'{name}.wav'
            self.assertTrue(p.exists(), name)
            rate, channels, codec, duration = probe(p)
            self.assertEqual((rate, channels, codec), (48000, 2, 'pcm_s16le'))
            self.assertAlmostEqual(duration, seconds, delta=.05, msg=name)
            self.assertLessEqual(peak_db(p), -1.0, name)
            before[name] = p.stat().st_mtime_ns
        hype_sounds.ensure_basics(self.d)
        after = {n: (hype_sounds.sounds_dir(self.d) / 'basic' / f'{n}.wav').stat().st_mtime_ns for n in before}
        self.assertEqual(before, after)

    def test_basics_from_many_threads_at_once(self):
        import threading
        self.assertIn('os.getpid()}.{threading.get_ident()}', Path(hype_sounds.__file__).read_text(encoding='utf-8'))
        got, errors = [], []

        def run():
            try:
                got.append(sorted(p.name for p in hype_sounds.ensure_basics(self.d)))
            except Exception as e:      # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        self.assertEqual(errors, [])
        self.assertEqual(got, [sorted(f'{n}.wav' for n in hype_sounds.BASICS)] * 4)
        folder = hype_sounds.sounds_dir(self.d) / 'basic'
        self.assertEqual([p.name for p in folder.iterdir() if '.tmp' in p.name], [])
        for name in hype_sounds.BASICS:
            self.assertTrue(hype_sounds.usable(folder / f'{name}.wav'), name)

    def test_unusable_basic_is_rewritten(self):
        hype_sounds.ensure_basics(self.d)
        bad = hype_sounds.sounds_dir(self.d) / 'basic' / 'pop.wav'
        bad.write_text('junk')
        hype_sounds.ensure_basics(self.d)
        self.assertTrue(hype_sounds.usable(bad))

    def test_library(self):
        pack = hype_sounds.sounds_dir(self.d) / 'meme'
        pack.mkdir()
        rows = []
        for name in ('09-gta-5-wasted', '22-explosion', '24-crowd-laughing'):
            tone(pack / f'{name}.wav')
            rows.append({'file': f'{name}.wav', 'name': name, 'seconds': .3})
        tone(pack / 'own.wav')
        rows.append({'file': 'own.wav', 'name': 'own', 'seconds': .3, 'tags': ['ding']})
        rows.append({'file': 'gone.wav', 'name': 'gone', 'seconds': 1})
        (pack / 'sounds.json').write_text(json.dumps(rows))
        library = hype_sounds.library(self.d)
        lib = {e['file']: e for e in library}
        self.assertEqual(lib['meme/22-explosion.wav']['tags'], ['boom', 'impact'])
        self.assertFalse(lib['meme/22-explosion.wav']['famous'])
        self.assertTrue(lib['meme/09-gta-5-wasted.wav']['famous'])
        self.assertEqual(lib['meme/own.wav']['tags'], ['ding'])
        self.assertFalse(lib['meme/own.wav']['famous'])
        self.assertNotIn('meme/gone.wav', lib)
        self.assertEqual(lib['meme/22-explosion.wav']['pack'], 'meme')
        keys = [(e['pack'], e['file']) for e in library]
        self.assertEqual(keys, sorted(keys))

    def test_corrupt_pack_skipped(self):
        pack = hype_sounds.sounds_dir(self.d) / 'bad'
        pack.mkdir()
        (pack / 'sounds.json').write_text('{not json')
        tone(pack / 'x.wav')
        hype_sounds.ensure_basics(self.d)
        files = [e['file'] for e in hype_sounds.library(self.d)]
        self.assertFalse([f for f in files if f.startswith('bad/')])
        self.assertIn('basic/boom.wav', files)

    def test_no_packs_basics_only(self):
        hype_sounds.ensure_basics(self.d)
        lib = hype_sounds.library(self.d)
        self.assertEqual([e['file'] for e in lib], sorted(f'basic/{n}.wav' for n in hype_sounds.BASICS))
        self.assertEqual(hype_sounds.pick(lib, ('laugh', 'pop'), False, 's'), 'basic/pop.wav')

    def test_usable(self):
        hype_sounds.ensure_basics(self.d)
        junk = self.d / 'x.wav'
        junk.write_text('not audio')
        self.assertFalse(hype_sounds.usable(junk))
        self.assertFalse(hype_sounds.usable(self.d / 'nope.wav'))
        self.assertTrue(hype_sounds.usable(hype_sounds.sounds_dir(self.d) / 'basic' / 'boom.wav'))

    def test_music(self):
        music = hype_sounds.sounds_dir(self.d) / 'music'
        music.mkdir()
        self.assertEqual(hype_sounds.music_tracks(self.d), [])
        self.assertIsNone(hype_sounds.music_for(self.d, 'auto', 's'))
        tone(music / 'b.wav', 1)
        tone(music / 'a.wav', 1)
        (music / 'notes.txt').write_text('x')
        self.assertEqual(hype_sounds.music_tracks(self.d), ['a.wav', 'b.wav'])
        self.assertIsNone(hype_sounds.music_for(self.d, 'none', 's'))
        first = hype_sounds.music_for(self.d, 'auto', 's')
        self.assertEqual(first, hype_sounds.music_for(self.d, 'auto', 's'))
        self.assertIn(first.name, ('a.wav', 'b.wav'))
        self.assertEqual(hype_sounds.music_for(self.d, 'b.wav', 's').name, 'b.wav')
        self.assertIsNone(hype_sounds.music_for(self.d, 'missing.wav', 's'))
        (music / 'bad.mp3').write_text('junk')
        self.assertIsNone(hype_sounds.music_for(self.d, 'bad.mp3', 's'))

    def test_music_names_with_dots_are_listed_and_play(self):
        music = hype_sounds.sounds_dir(self.d) / 'music'
        (music / 'Emotional').mkdir(parents=True)
        tone(music / 'Emotional' / 'lucid..mp3', .5)
        tone(music / 'Ew..wav', .5)
        tone(music / 'Emotional' / 'zero​width.wav', .5)        # not printable: music_name refuses it, so it is not offered
        self.assertEqual(hype_sounds.music_tracks(self.d), ['Emotional/lucid..mp3', 'Ew..wav'])
        for name in hype_sounds.music_tracks(self.d):
            self.assertEqual(hype_sounds.music_for(self.d, name, 's').relative_to(music).as_posix(), name)

    def test_music_mood_folders(self):
        music = hype_sounds.sounds_dir(self.d) / 'music'
        for rel in ('Funny/f1.wav', 'Funny/f2.wav', 'Dark Vibe/d (live) #2.wav', 'best/b.wav', 'top.wav', 'Funny/Deep/x.wav'):
            (music / rel).parent.mkdir(parents=True, exist_ok=True)
            tone(music / rel, .5)
        (music / 'Funny' / 'notes.txt').write_text('x')
        (music / 'Happy').mkdir()
        (music / 'Happy' / 'junk.mp3').write_text('junk')
        self.assertEqual(hype_sounds.music_tracks(self.d),
                         ['Dark Vibe/d (live) #2.wav', 'Funny/f1.wav', 'Funny/f2.wav', 'Happy/junk.mp3', 'best/b.wav', 'top.wav'])
        rel = lambda p: p.relative_to(music).as_posix()        # noqa: E731
        funny = {rel(hype_sounds.music_for(self.d, 'auto', f's{i}', 'funny')) for i in range(30)}
        self.assertEqual(funny, {'Funny/f1.wav', 'Funny/f2.wav'})        # Happy/junk.mp3 is not usable
        self.assertEqual(rel(hype_sounds.music_for(self.d, 'auto', 's', 'shock')), 'Dark Vibe/d (live) #2.wav')
        self.assertEqual(rel(hype_sounds.music_for(self.d, 'auto', 's')), 'best/b.wav')       # folder names ignore case
        self.assertEqual(rel(hype_sounds.music_for(self.d, 'auto', 's', None)), 'best/b.wav')
        self.assertEqual(hype_sounds.music_for(self.d, 'auto', 'q', 'funny'), hype_sounds.music_for(self.d, 'auto', 'q', 'funny'))
        anything = {rel(hype_sounds.music_for(self.d, 'auto', f's{i}', 'wholesome')) for i in range(40)}   # only junk there: all
        self.assertTrue(anything <= {'Dark Vibe/d (live) #2.wav', 'Funny/f1.wav', 'Funny/f2.wav', 'best/b.wav', 'top.wav'})
        self.assertGreater(len(anything), 1)
        self.assertEqual(rel(hype_sounds.music_for(self.d, 'Funny/f2.wav', 's', 'shock')), 'Funny/f2.wav')
        self.assertEqual(rel(hype_sounds.music_for(self.d, 'top.wav', 's')), 'top.wav')
        for bad in ('Funny/../top.wav', 'Funny/Deep/x.wav', 'Happy/junk.mp3', 'Funny/none.wav', '/top.wav', '..\\top.wav',
                    'C:top.wav', 'Funny\\f1.wav', '../music/top.wav'):
            self.assertIsNone(hype_sounds.music_for(self.d, bad, 's'), bad)
        self.assertEqual(hype_sounds.MOOD_FOLDERS[None], ('General Energetic', 'Energetic', 'BEST'))
        self.assertEqual(hype_sounds.MOOD_FOLDERS['funny'], ('Funny', 'Happy'))
        self.assertEqual(hype_sounds.MOOD_FOLDERS['shock'], ('Dark Vibe', 'Weird-Mysterious', 'Energetic'))
        self.assertEqual(hype_sounds.MOOD_FOLDERS['wholesome'], ('Emotional', 'Happy', 'Inspiring'))

    def test_endpoints(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        hype_sounds.attach(app, self.d)
        client = TestClient(app)
        got = client.get('/hype/sounds').json()
        self.assertIn('basic/boom.wav', [s['file'] for s in got['sounds']])
        self.assertEqual(got['music'], [])
        self.assertEqual(client.get('/hype/sound/basic/boom.wav').status_code, 200)
        self.assertEqual(client.get('/hype/sound/basic/..%2F..%2Fapp.py').status_code, 404)
        self.assertEqual(client.get('/hype/sound/basic/none.wav').status_code, 404)


    def test_music_routes(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        hype_sounds.ensure_basics(self.d)
        funny = hype_sounds.sounds_dir(self.d) / 'music' / 'Funny'
        funny.mkdir(parents=True)
        shutil.copy(hype_sounds.path_of(self.d, 'basic/boom.wav'), funny / 'lol..track.wav')
        words = [{'start': 0.5, 'end': 0.9, 'text': 'hahaha'}]
        (self.d / 'clip1.json').write_text(json.dumps({'settings': {'id': 'src', 'start': 3, 'words': words}}), encoding='utf-8')
        app = FastAPI()
        hype_sounds.attach(app, self.d)
        client = TestClient(app)
        self.assertEqual(client.get('/hype/music_pick', params={'file': 'clip1'}).json(), {'track': 'Funny/lol..track.wav'})
        want = hype_sounds.music_for(self.d, 'auto', hype.seed({'id': 'src', 'start': 3}), hype.mood(words))
        self.assertEqual(Path(want).name, 'lol..track.wav')                       # the same pick as the export
        self.assertEqual(client.get('/hype/music_pick', params={'file': 'clip1', 'choice': 'none'}).json(), {'track': None})
        self.assertEqual(client.get('/hype/music_pick', params={'file': '../x'}).status_code, 404)
        self.assertEqual(client.get('/hype/music_pick', params={'file': 'nope'}).status_code, 404)
        self.assertEqual(client.get('/hype/music/Funny/lol..track.wav').status_code, 200)
        for bad in ('Funny/..%2F..%2Fclip1.json', 'Funny/missing.wav', '..%2Fclip1.json'):
            self.assertEqual(client.get('/hype/music/' + bad).status_code, 404, bad)

class Pick(unittest.TestCase):
    LIB = [{'file': f'm/{i}.wav', 'tags': ['laugh'] if i % 2 else ['shock'], 'famous': i % 3 == 0} for i in range(12)]

    def famous_of(self, file):
        return next(e for e in self.LIB if e['file'] == file)['famous']

    def test_pick(self):
        for i in range(50):
            self.assertFalse(self.famous_of(hype_sounds.pick(self.LIB, ('laugh', 'shock'), False, f's{i}')))
            self.assertFalse(self.famous_of(hype_sounds.pick(self.LIB, ('shock',), False, f's{i}')))
        self.assertTrue(any(self.famous_of(hype_sounds.pick(self.LIB, ('shock',), True, f's{i}')) for i in range(50)))
        self.assertEqual(hype_sounds.pick(self.LIB, ('laugh',), False, 'x'), hype_sounds.pick(self.LIB, ('laugh',), False, 'x'))
        first = hype_sounds.pick(self.LIB, ('laugh',), False, 'x')
        for i in range(20):
            self.assertNotEqual(hype_sounds.pick(self.LIB, ('laugh',), False, f'x{i}', used=(first,)), first)
        self.assertIsNone(hype_sounds.pick(self.LIB, ('nope',), True, 's'))
        only = [{'file': 'a/x.wav', 'tags': ['pop'], 'famous': False}]
        self.assertEqual(hype_sounds.pick(only, ('pop',), False, 's', used=('a/x.wav',)), 'a/x.wav')

    def test_path_of_is_safe(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / 'x.wav').write_text('x')
        for bad in ('../x.wav', 'C:/x.wav', 'basic/../../x.wav', '/x.wav', 'basic\\..\\..\\x.wav'):
            self.assertIsNone(hype_sounds.path_of(d, bad), bad)
        (hype_sounds.sounds_dir(d) / 'basic').mkdir()
        (hype_sounds.sounds_dir(d) / 'basic' / 'ok.wav').write_text('x')
        self.assertIsNotNone(hype_sounds.path_of(d, 'basic/ok.wav'))
        self.assertIsNone(hype_sounds.path_of(d, 'basic/missing.wav'))


class Variants(unittest.TestCase):
    LIB = [{'file': 'basic/zoomin.wav', 'tags': ['zoomin', 'whoosh'], 'famous': False},
           {'file': 'basic/boom.wav', 'tags': ['boom'], 'famous': False},
           {'file': 'basic/bass.wav', 'tags': ['bass', 'boom', 'impact'], 'famous': False}]

    def test_a_lone_candidate_is_pooled_with_the_next_tag(self):
        got = {hype_sounds.pick(self.LIB, ('zoomin', 'boom'), False, s) for s in 'abcdefghij'}
        self.assertEqual(got, {'basic/zoomin.wav', 'basic/boom.wav', 'basic/bass.wav'})

    def test_avoid_the_previous_sound(self):
        for s in 'abcdefghij':
            self.assertNotEqual(hype_sounds.pick(self.LIB, ('zoomin', 'boom'), False, s, avoid='basic/zoomin.wav'), 'basic/zoomin.wav')
        only = [{'file': 'basic/pop.wav', 'tags': ['pop'], 'famous': False}]
        self.assertEqual(hype_sounds.pick(only, ('pop',), False, 'a', avoid='basic/pop.wav'), 'basic/pop.wav')   # nothing else


class BasicsVersion(Temp):
    def test_old_basics_are_made_again(self):
        folder = hype_sounds.sounds_dir(self.d) / 'basic'
        folder.mkdir(parents=True)
        (folder / '.version').write_text('1', encoding='utf-8')
        made = []
        with mock.patch.object(hype_sounds, '_make_basic', lambda name, target: made.append(name) or target.write_bytes(b'x' * 2000) or True),                 mock.patch.object(hype_sounds, 'usable', lambda p: True):
            hype_sounds.ensure_basics(self.d)
            self.assertEqual(sorted(made), sorted(hype_sounds.BASICS))
            self.assertEqual((folder / '.version').read_text(encoding='utf-8'), str(hype_sounds.BASICS_VERSION))
            made.clear()
            hype_sounds.ensure_basics(self.d)
            self.assertEqual(made, [])                       # current: nothing made again
        rows = json.loads((folder / 'sounds.json').read_text(encoding='utf-8'))
        self.assertEqual(next(r for r in rows if r['name'] == 'bass')['tags'], ['bass', 'boom', 'impact'])


if __name__ == '__main__':
    unittest.main()
