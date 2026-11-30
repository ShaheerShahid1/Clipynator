"""Hype edit: the sound library. Packs live in data/sounds/<pack>/sounds.json (one level deep); the meme pack's tags come
from MEME by file name, the seven basics are generated once with FFmpeg, and data/sounds/music holds the music beds."""
import hashlib
import json
import logging
import math
import os
import subprocess
import threading
from pathlib import Path

import hype

log = logging.getLogger(__name__)

BASICS = {'whoosh': .5, 'swish': .28, 'boom': 1.1, 'bass': .8, 'impact': .6, 'zoomin': .35, 'camera': .25, 'glitch': .5,
          'riser': 1.2, 'ding': 1.0, 'pop': .15, 'sting': 1.2}
BASICS_VERSION = 2          # bump when a recipe changes: ensure_basics then makes every basic again
# extra tags a basic is found by (its own name is always a tag): what each kind of cue looks for (hype.SOUND_TAGS)
BASIC_TAGS = {'swish': ('whoosh', 'flash'), 'bass': ('boom', 'impact'), 'zoomin': ('whoosh',), 'camera': ('flash',),
              'glitch': ('impact',)}
_LIMIT = 'alimiter=limit=0.85:level=disabled'                  # -1.4 dBFS peak ceiling, no auto-levelling
_NOISE = '(random(0)*2-1)'
# Layered, saturated designs (tanh soft-clips the low end so a boom reads on phone speakers; noise transients give the attack)
_RECIPES = {
    'whoosh': ('anoisesrc=d=0.5:c=pink:r=48000:a=1',
               'highpass=f=250,lowpass=f=6000,bandpass=f=1400:width_type=o:w=2.4,aphaser=type=t:speed=2:decay=0.5,volume=14,'
               'afade=t=in:curve=exp:d=0.3,afade=t=out:st=0.3:d=0.2'),
    'swish': ('anoisesrc=d=0.28:c=white:r=48000:a=1',
              'highpass=f=1800,lowpass=f=9000,volume=3,afade=t=in:curve=exp:d=0.14,afade=t=out:st=0.14:d=0.14'),
    'boom': (f"aevalsrc='0.95*tanh(2.6*(sin(2*PI*(88*t-10*t*t))*exp(-2.6*t)+0.6*sin(2*PI*(176*t-20*t*t))*exp(-4.5*t)))"
             f"+0.3*{_NOISE}*exp(-70*t)':d=1.1:s=48000", 'lowpass=f=2200,afade=t=in:d=0.003,afade=t=out:st=0.95:d=0.15'),
    'bass': ("aevalsrc='0.95*tanh(2.8*sin(2*PI*(75*t+4*(1-exp(-25*t))))*exp(-3.2*t))':d=0.8:s=48000",
             'lowpass=f=1600,afade=t=in:d=0.003,afade=t=out:st=0.68:d=0.12'),
    'impact': (f"aevalsrc='0.9*tanh(2.2*(sin(2*PI*(90*t+3*(1-exp(-30*t))))*exp(-6*t)+0.7*{_NOISE}*exp(-28*t)))':d=0.6:s=48000",
               'lowpass=f=5000,afade=t=in:d=0.002,afade=t=out:st=0.5:d=0.1'),
    'zoomin': (f"aevalsrc='0.55*{_NOISE}*pow(t/0.35,3)+0.35*sin(2*PI*(300*t+1500*t*t))*pow(t/0.35,2)':d=0.35:s=48000",
               'bandpass=f=2200:width_type=o:w=3,volume=2.5,afade=t=out:st=0.32:d=0.03'),
    'camera': (f"aevalsrc='0.9*{_NOISE}*(exp(-140*t)+0.7*exp(-140*(t-0.09))*gte(t,0.09))':d=0.25:s=48000",
               'highpass=f=1500,lowpass=f=9000,volume=4,afade=t=out:st=0.2:d=0.05'),
    'glitch': (f"aevalsrc='0.6*{_NOISE}*gt(sin(2*PI*14*t),0)*exp(-2*t)+0.4*sin(2*PI*800*t)*gt(sin(2*PI*22*t),0.3)*exp(-3*t)'"
               ':d=0.5:s=48000', 'bandpass=f=1800:width_type=o:w=3,volume=2,afade=t=out:st=0.42:d=0.08'),
    'riser': (f"aevalsrc='0.5*sin(2*PI*(200*t+330*t*t))*pow(t/1.2,2)+0.35*{_NOISE}*pow(t/1.2,3)':d=1.2:s=48000",
              'highpass=f=250,volume=1.6,afade=t=out:st=1.12:d=0.08'),
    'ding': ("aevalsrc='0.6*(sin(2*PI*880*t)*exp(-5*t)+0.4*sin(2*PI*1760*t)*exp(-8*t))':d=1.0:s=48000",
             'afade=t=in:d=0.002,afade=t=out:st=0.9:d=0.1'),
    'pop': ("aevalsrc='0.9*sin(2*PI*(900*t-3000*t*t))*exp(-25*t)':d=0.15:s=48000", 'afade=t=in:d=0.001,afade=t=out:st=0.12:d=0.03'),
    'sting': ("aevalsrc='0.3*(sin(2*PI*220*t)+sin(2*PI*277.18*t)+sin(2*PI*329.63*t)+0.5*sin(2*PI*440*t))*exp(-2.5*t)':d=1.2:s=48000",
              'afade=t=in:d=0.005,afade=t=out:st=1.1:d=0.1'),
}

_generic = lambda *tags: (tags, False)       # noqa: E731
_famous = lambda *tags: (tags, True)         # noqa: E731
MEME = {
    '01-windows-error.wav': _famous('fail', 'shock'),
    '02-microsoft-windows-startup.wav': _famous('transition', 'sting'),
    '03-goat-scream.wav': _generic('laugh', 'shock'),
    '04-who-are-you.wav': _generic('shock'),
    '05-fbi-open-up.wav': _generic('impact', 'shock'),
    '06-dramatic-fart.wav': _generic('laugh'),
    '07-taco-bell.wav': _famous('impact', 'hype'),
    '08-a-few-moments-later.wav': _famous('transition'),
    '09-gta-5-wasted.wav': _famous('fail', 'shock'),
    '10-distorted-windows-startup.wav': _famous('fail', 'transition'),
    '11-no-god-please-no.wav': _generic('shock'),
    '12-oh-my-god-ninja.wav': _famous('shock', 'hype'),
    '13-heavenly-music.wav': _famous('wholesome', 'sting'),
    '14-dramatic-sound.wav': _generic('sting', 'shock'),
    '15-just-do-it.wav': _famous('hype'),
    '16-hey-that-s-pretty-good.wav': _famous('wholesome', 'laugh'),
    '17-2-hours-later.wav': _famous('transition'),
    '18-dolphins.wav': _famous('wholesome', 'laugh'),
    '19-drum-roll.wav': _generic('riser'),
    '20-mario-kart-start.wav': _famous('riser', 'hype'),
    '21-easy.wav': _famous('hype', 'wholesome'),
    '22-explosion.wav': _generic('boom', 'impact'),
    '23-hey-what-happened.wav': _generic('shock'),
    '24-crowd-laughing.wav': _generic('laugh'),
    '25-inception-horns.wav': _famous('boom', 'sting'),
    '26-rubber-duck.wav': _generic('pop', 'laugh'),
    '27-cartoon-running.wav': _generic('whoosh'),
    '28-falcon-punch.wav': _famous('impact', 'hype'),
    '29-crickets.wav': _generic('awkward'),
    '30-distortion.wav': _generic('impact', 'boom'),
    '31-shots-fired.wav': _generic('impact'),
    '32-titanic-flute-fail.wav': _famous('fail', 'sting'),
}

_usable_cache = {}
_basics_lock = threading.Lock()     # one thread at a time checks and writes the basics


def sounds_dir(data):
    path = Path(data) / 'sounds'
    path.mkdir(parents=True, exist_ok=True)
    return path


def usable(path):
    """True when ffprobe finds an audio stream with a duration above zero (cached per path, mtime and size)."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return False
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key in _usable_cache:
        return _usable_cache[key]
    ok = False
    try:
        run = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_type:format=duration',
                              '-of', 'json', str(path)], capture_output=True, text=True, timeout=30)
        info = json.loads(run.stdout or '{}')
        ok = run.returncode == 0 and bool(info.get('streams')) and float(info.get('format', {}).get('duration') or 0) > 0
    except Exception:      # noqa: BLE001 - a broken file or a missing ffprobe is just "not usable"
        ok = False
    _usable_cache[key] = ok
    return ok


def _make_basic(name, target):
    source, filters = _RECIPES[name]
    tmp = target.with_name(f'.{name}.{os.getpid()}.{threading.get_ident()}.tmp.wav')     # unique per process and thread
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', source, '-af', f'{filters},{_LIMIT}', '-ac', '2', '-ar', '48000',
           '-c:a', 'pcm_s16le', '-t', f'{BASICS[name]}', str(tmp)]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if run.returncode != 0:
            raise RuntimeError(run.stderr.strip()[-300:])
        try:
            os.replace(tmp, target)
        except OSError:     # Windows: another process wrote it first and has it open; use that one
            if not (target.is_file() and usable(target)):
                raise
            tmp.unlink()
        return True
    except Exception as e:      # noqa: BLE001 - never raised: that cue is simply silent
        log.warning('hype basic sound %s could not be generated: %s', name, e)
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def ensure_basics(data):
    """Write the missing or unusable basics (and basic/sounds.json). Existing good files are left alone."""
    folder = sounds_dir(data) / 'basic'
    folder.mkdir(parents=True, exist_ok=True)
    with _basics_lock:
        paths = []
        stamp = folder / '.version'
        try:
            fresh = stamp.read_text(encoding='utf-8').strip() == str(BASICS_VERSION)
        except OSError:
            fresh = False
        for name in BASICS:
            target = folder / f'{name}.wav'
            if (fresh and target.exists() and usable(target)) or _make_basic(name, target):
                paths.append(target)
        if len(paths) == len(BASICS):
            try:
                stamp.write_text(str(BASICS_VERSION), encoding='utf-8')
            except OSError as e:
                log.warning('hype basics version could not be written: %s', e)
        rows = [{'file': f'{p.stem}.wav', 'name': p.stem, 'seconds': BASICS[p.stem], 'tags': [p.stem, *BASIC_TAGS.get(p.stem, ())],
                 'famous': False} for p in paths]
        text = json.dumps(rows, indent=1)
        index = folder / 'sounds.json'
        try:
            if not index.exists() or index.read_text(encoding='utf-8') != text:
                index.write_text(text, encoding='utf-8')
        except OSError as e:
            log.warning('hype basics index could not be written: %s', e)
    return paths


def _clean_tags(value):
    return [t for t in value if isinstance(t, str) and t] if isinstance(value, list) else None


def library(data):
    """Every sound of every pack: {'file': '<pack>/<name>', 'name', 'seconds', 'tags', 'famous', 'pack'}, sorted by (pack, file)."""
    root = sounds_dir(data)
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and p.name != 'music'):
        try:
            rows = json.loads((folder / 'sounds.json').read_text(encoding='utf-8'))
            if isinstance(rows, dict):
                rows = rows.get('sounds')
            if not isinstance(rows, list):
                continue
        except (OSError, ValueError):
            continue
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('file'), str):
                continue
            name = row['file']
            if '/' in name or '\\' in name or name.startswith('.') or not hype.sound_name(f'{folder.name}/{name}') \
                    or not (folder / name).is_file():
                continue                        # a name hype.cue would refuse is never offered (the export would fail)
            tags, famous = _clean_tags(row.get('tags')), row.get('famous')
            if folder.name == 'meme' and name in MEME:
                tags = list(MEME[name][0]) if tags is None else tags
                famous = MEME[name][1] if not isinstance(famous, bool) else famous
            try:
                seconds = round(float(row.get('seconds') or 0), 3)
            except (TypeError, ValueError):
                seconds = 0.0
            out.append({'file': f'{folder.name}/{name}', 'name': str(row.get('name') or Path(name).stem), 'seconds': seconds,
                        'tags': tags or [], 'famous': famous if isinstance(famous, bool) else False, 'pack': folder.name})
    out.sort(key=lambda e: (e['pack'], e['file']))
    return out


def _index(seed, count):
    return int(hashlib.sha1(str(seed).encode('utf-8')).hexdigest(), 16) % count


def pick(lib, tags, famous, seed, used=(), avoid=None):
    """The file for the first tag that has candidates (famous ones only when `famous`), seeded and avoiding `used`; when that tag
    has a single candidate the next tag's are pooled with it, so cues of one kind do not all sound the same. `avoid` (the previous
    cue's sound) is skipped while any other candidate is left."""
    for n, tag in enumerate(tags):
        found = [e for e in lib if tag in e.get('tags', ()) and (famous or not e.get('famous'))]
        if not found:
            continue
        if len(found) < 2:
            for more in tags[n + 1:]:
                found += [e for e in lib if more in e.get('tags', ()) and (famous or not e.get('famous')) and e not in found]
                if len(found) >= 2:
                    break
        fresh = [e for e in found if e['file'] not in used and e['file'] != avoid]
        found = fresh or [e for e in found if e['file'] != avoid] or found
        return found[_index(seed, len(found))]['file']
    return None


# Auto music by the clip's mood (hype.mood): the owner's mood folders in data/sounds/music, compared ignoring case.
MOOD_FOLDERS = {'funny': ('Funny', 'Happy'), 'shock': ('Dark Vibe', 'Weird-Mysterious', 'Energetic'),
                'wholesome': ('Emotional', 'Happy', 'Inspiring'), None: ('General Energetic', 'Energetic', 'BEST')}


def _is_track(path):
    return path.is_file() and not path.name.startswith('.') and path.suffix.lower() in hype.MUSIC_EXT


def music_tracks(data):
    """Music files relative to data/sounds/music: 'file.mp3' at the top and 'Mood/file.mp3' one folder deep, sorted. Only names
    hype.music_name accepts are listed, so the menu never offers a track that Apply would refuse."""
    folder = sounds_dir(data) / 'music'
    if not folder.is_dir():
        return []
    out = []
    for p in folder.iterdir():
        if p.is_dir() and not p.name.startswith('.'):
            out.extend(f'{p.name}/{q.name}' for q in p.iterdir() if _is_track(q))
        elif _is_track(p):
            out.append(p.name)
    return sorted(name for name in out if hype.music_name(name))


def _music_path(data, name):
    """The track's path when `name` is a valid relative track name that stays inside data/sounds/music and exists, else None."""
    if not hype.music_name(name):
        return None
    folder = sounds_dir(data) / 'music'
    try:
        root = folder.resolve()
        (root / name).resolve().relative_to(root)
    except (OSError, ValueError):
        return None
    path = folder / name
    return path if path.is_file() else None


def _first_usable(folder, tracks, seed):
    """The track at the seed's place, or the next one after it that plays (only as many probes as needed)."""
    start = _index(seed, len(tracks)) if tracks else 0
    for k in range(len(tracks)):
        path = folder / tracks[(start + k) % len(tracks)]
        if usable(path):
            return path
    return None


def music_for(data, choice, seed, mood=None):
    """None for 'none' or nothing usable. 'auto' picks by seed from the mood's folders (MOOD_FOLDERS; unknown mood = None),
    else from every track; a named track ('file.mp3' or 'Mood/file.mp3') is used only when it exists under music/ and plays."""
    if choice == 'none' or not isinstance(choice, str):
        return None
    folder = sounds_dir(data) / 'music'
    if choice == 'auto':
        tracks = music_tracks(data)
        wanted = {f.lower() for f in MOOD_FOLDERS.get(mood if isinstance(mood, str) else None, MOOD_FOLDERS[None])}
        mooded = [t for t in tracks if '/' in t and t.split('/', 1)[0].lower() in wanted]
        return _first_usable(folder, mooded, seed) or _first_usable(folder, tracks, seed)
    path = _music_path(data, choice)
    return path if path is not None and usable(path) else None


def path_of(data, file):
    """The file's path when it stays inside data/sounds and exists, else None."""
    if not isinstance(file, str) or not file or '\\' in file or ':' in file or file.startswith('/'):
        return None
    root = sounds_dir(data).resolve()
    try:
        path = (root / file).resolve()
        path.relative_to(root)
    except (OSError, ValueError):
        return None
    return path if path.is_file() else None


SOUND_MAX = 2.5          # a cue sound plays at most this long
SOUND_FADE = .15
SOUND_VOLUME = .8
MUSIC_VOLUME = .35       # the bed ends about 10 dB under the voice once ducked (was .10 / ratio 6: 22 dB under, inaudible)
MUSIC_FADE = .8
DUCK = 'sidechaincompress=threshold=0.06:ratio=2.5:attack=15:release=350'
_STEREO = 'aresample=48000,aformat=channel_layouts=stereo'


def music_volume_expr(points, base=MUSIC_VOLUME):
    """FFmpeg volume expression for the music bed: `base` times the owner's volume points [{at, vol}] joined by straight lines
    (flat before the first and after the last point); just the number `base` without points."""
    pts = sorted(((float(q['at']), float(q['vol'])) for q in points or () if isinstance(q, dict)), key=lambda q: q[0])
    if not pts:
        return f'{base:.4f}'
    expr = f'{pts[-1][1]:.3f}'
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        ramp = f'{v0:.3f}+({v1:.3f}-{v0:.3f})*(t-{t0:.3f})/{max(t1 - t0, 1e-3):.3f}'
        expr = f'if(lt(t,{t1:.3f}),{ramp},{expr})'
    expr = f'if(lt(t,{pts[0][0]:.3f}),{pts[0][1]:.3f},{expr})'
    return f'{base:.4f}*({expr})'


def audio_graph(cues, duration, source, has_audio, data, add_input, *, music=None, out_duration=None, end_at=None, seed='',
                music_vol=None, music_pts=None, music_start=None):
    """filter_complex piece that mixes the cue sounds (and the music bed, ducked under the voice) over `source` into [hype_mix].
    Each cue sound is cut where the next sounded cue starts or the output ends (2.5 s at most) and faded out inside that, so
    nothing is chopped by -t; `end_at` adds the ending card's
    sting. A cue's own 'cut' (s) shortens its sound and 'vol' (0..2) scales it; `music_vol` scales the bed and `music_pts` (volume
    points) shape it over time, before the ducking; `music_start` (s) is where in the track the bed begins. A cue whose sound is missing or does not play stays silent. '' when there is
    nothing to add."""
    lib = library(data) if data is not None else []
    seconds = {e['file']: e['seconds'] for e in lib}
    sounded = []                        # (at, file, path) in time order, only sounds that play
    paths = {}
    for c in cues or ():
        file = c.get('sound') if isinstance(c, dict) else None
        if not file:
            continue
        if file not in paths:
            path = path_of(data, file) if data is not None else None
            paths[file] = path if path is not None and usable(path) else None
        if paths[file] is not None:
            sounded.append((float(c['at']), file, paths[file], c.get('cut'), c.get('vol')))
    if end_at is not None:
        file = pick(lib, hype.SOUND_TAGS['end'], False, f'{seed}:end')
        path = path_of(data, file) if file else None
        if path is not None and usable(path):
            sounded.append((float(end_at), file, path, None, None))
    sounded.sort(key=lambda s: s[0])
    if music is not None and not usable(music):
        music = None
    if not sounded and music is None and end_at is None:
        return ''

    out = max(float(duration), float(out_duration or 0))
    if has_audio or source != '[0:a]':
        voice = f'{source}{_STEREO}'
    else:
        voice = f'anullsrc=r=48000:cl=stereo:d={duration:.3f}'
    if out_duration is not None and out_duration > duration:
        voice += f',apad=whole_dur={out_duration:.3f}'
    parts = [voice + (',asplit=2[hyv][hysc]' if music is not None else '[hyv]')]
    mix = ['[hyv]']

    order, uses = [], {}                # unique sounds in first-use order, and how many cues use each
    for _, file, *_ in sounded:
        if file not in uses:
            order.append(file)
            uses[file] = 0
        uses[file] += 1
    labels = {}
    for u, file in enumerate(order):
        path = next(p for _, f, p, *_ in sounded if f == file)
        i = add_input(['-i', str(path)])
        k = uses[file]
        outs = [f'[hys{u}_{j}]' for j in range(k)]
        parts.append(f'[{i}:a]{_STEREO}' + (f',asplit={k}' if k > 1 else '') + ''.join(outs))
        labels[file] = outs
    for n, (at, file, _, cut, vol) in enumerate(sounded):
        nxt = sounded[n + 1][0] if n + 1 < len(sounded) else math.inf
        length = min(SOUND_MAX, seconds.get(file) or SOUND_MAX, nxt - at, out - at)      # the last one fades before the end
        if cut is not None:
            length = min(length, float(cut))                                       # the owner cut this sound shorter
        length = max(.01, length)
        fade = min(SOUND_FADE, length / 2)
        level = SOUND_VOLUME * (1.0 if vol is None else float(vol))
        parts.append(f'{labels[file].pop(0)}atrim=0:{length:.3f},afade=t=out:st={max(0.0, length - fade):.3f}:d={fade:g},'
                     f'volume={level:g},adelay={round(at * 1000)}:all=1[hyc{n}]')
        mix.append(f'[hyc{n}]')

    if music is not None:
        i = add_input(['-stream_loop', '-1', '-i', str(music)])
        base = MUSIC_VOLUME * (1.0 if music_vol is None else float(music_vol))
        level = f'volume={round(base, 3):g}' if not music_pts else f"volume='{music_volume_expr(music_pts, base)}':eval=frame"
        skip = max(0.0, float(music_start or 0))
        parts.append(f'[{i}:a]{_STEREO},atrim={skip:g}:{skip + out:.3f},asetpts=PTS-STARTPTS,{level},'
                     f'afade=t=out:st={max(0.0, out - MUSIC_FADE):.3f}:d={MUSIC_FADE}[hymu]')
        parts.append(f'[hymu][hysc]{DUCK}[hymd]')
        mix.append('[hymd]')
    parts.append(''.join(mix) + f'amix=inputs={len(mix)}:duration=first:normalize=0[hype_mix]')
    return ';'.join(parts)


def attach(app, data):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse

    @app.get('/hype/sounds')
    def sounds():
        ensure_basics(data)
        return {'sounds': library(data), 'music': music_tracks(data)}

    @app.get('/hype/music/{name:path}')
    def music_file(name: str):
        path = _music_path(data, name)
        if path is None:
            raise HTTPException(404, 'Music not found.')
        return FileResponse(path)

    @app.get('/hype/music_pick')
    def music_pick(file: str, choice: str = 'auto'):
        """The track a clip's music choice plays (Auto picks by the clip's mood and seed, exactly as its export will):
        {'track': 'Mood/file.mp3' or None}."""
        import re
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', file or ''):
            raise HTTPException(404, 'Clip not found.')
        try:
            settings = json.loads((Path(data) / (file + '.json')).read_text(encoding='utf-8')).get('settings') or {}
        except (OSError, ValueError):
            raise HTTPException(404, 'Clip not found.')
        words = settings.get('words') if isinstance(settings.get('words'), list) else []
        path = music_for(data, choice if isinstance(choice, str) and choice else 'auto', hype.seed(settings), hype.mood(words))
        if path is None:
            return {'track': None}
        try:
            return {'track': Path(path).resolve().relative_to((sounds_dir(data) / 'music').resolve()).as_posix()}
        except (OSError, ValueError):
            return {'track': None}

    @app.get('/hype/sound/{pack}/{name}')
    def sound(pack: str, name: str):
        path = path_of(data, f'{pack}/{name}')
        if path is None:
            raise HTTPException(404, 'Sound not found.')
        return FileResponse(path)
