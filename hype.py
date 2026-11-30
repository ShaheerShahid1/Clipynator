"""Hype edit: setting keys and validation (punch zooms, shakes, flashes, speed lines, emoji pops, cue sounds, music bed,
ending card and stage directions). With `hype` absent or false nothing here changes an export; the keys are still validated."""
import hashlib
import math
import re
import subprocess

import numpy as np

import caption_look
import excite
import styling

STYLE_KEYS = ('hype', 'hype_level', 'hype_famous', 'hype_music', 'hype_caps')        # saved in creator styles too
CLIP_KEYS = ('hype_cues', 'hype_end', 'hype_stage', 'hype_span', 'hype_ai', 'hype_music_vol', 'hype_music_pts', 'hype_music_start')     # one clip's edit only
KEYS = STYLE_KEYS + CLIP_KEYS
LEVELS = ('light', 'medium', 'max')
KINDS = ('zoom', 'shake', 'flash', 'speed', 'emoji', 'whoosh')
EMOJI = ('😂', '💀', '😭', '❤️', '🔥', '🥹')
FLASH_COLOURS = ('#FFFFFF', '#FFE600', '#FF3B3B')
FOCUS = ('face', 'middle')
DUR = {'zoom': .87, 'shake': .4, 'flash': .15, 'speed': .35, 'emoji': .9, 'whoosh': .4}
END_CARD = 1.2
MAX_CUES = 60
VOL_MAX = 2.0           # a cue sound's / the music's volume: 0 (muted) .. 2 (twice as loud)
CUT_MIN, CUT_MAX = .05, 2.5     # a cue sound cut to this many seconds (hype_sounds.SOUND_MAX)
MAX_POINTS = 20         # music volume points
MUSIC_ERROR = 'Check the music volume points.'
MUSIC_EXT = ('.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac')
SOUND_EXT = ('.wav', '.mp3', '.ogg', '.m4a', '.flac')
_CAPTION_BASE = ('caption_style', 'caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline',
                 'caption_max_words', 'caption_y')
MAX_AT = 600.0          # longest clip (app.source_range)
STAGE_DUR = (.5, 4.0)
STAGE_DEFAULT = 2.0

CUE_ERROR = 'Check the Hype effects: one of them is not valid.'
_HEX = re.compile(r'#[0-9A-Fa-f]{6}')


def __getattr__(name):
    """CAPTION_KEYS is read at call time, so caption look keys added to caption_look.KEYS are included."""
    if name == 'CAPTION_KEYS':
        return _CAPTION_BASE + tuple(caption_look.KEYS)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def _number(value, lo, hi, message):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(message)
    value = float(value)
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(message)
    return value


def _flag(value, default, message):
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(message)
    return value


def cue(value):
    """One Hype effect, normalised: {kind, at, dur, sound, auto} plus emoji (emoji), color (flash) or focus (zoom).
    Raises ValueError(CUE_ERROR) on any bad value."""
    if not isinstance(value, dict) or value.get('kind') not in KINDS:
        raise ValueError(CUE_ERROR)
    kind = value['kind']
    at = _number(value.get('at'), 0, MAX_AT, CUE_ERROR)
    dur = value.get('dur')
    dur = DUR[kind] if dur is None else _number(dur, .05, 3, CUE_ERROR)
    sound = value.get('sound')
    if sound in (None, ''):
        sound = None
    elif not sound_name(sound):
        raise ValueError(CUE_ERROR)
    out = {'kind': kind, 'at': at, 'dur': dur, 'sound': sound}
    if kind == 'emoji':
        emoji = value.get('emoji')
        emoji = EMOJI[0] if emoji in (None, '') else emoji
        if emoji not in EMOJI:
            raise ValueError(CUE_ERROR)
        out['emoji'] = emoji
    elif kind == 'flash':
        color = value.get('color')
        color = FLASH_COLOURS[0] if color in (None, '') else color
        if not isinstance(color, str) or not _HEX.fullmatch(color):
            raise ValueError(CUE_ERROR)
        out['color'] = color.upper()
    elif kind == 'zoom':
        focus = value.get('focus')
        focus = 'middle' if focus in (None, '') else focus
        if focus not in FOCUS:
            raise ValueError(CUE_ERROR)
        out['focus'] = focus
    vol, cut = value.get('vol'), value.get('cut')
    if vol is not None:
        vol = round(_number(vol, 0, VOL_MAX, CUE_ERROR), 3)
        if vol != 1:
            out['vol'] = vol            # kept only when it is not the default, so untouched cues look as before
    if cut is not None:
        out['cut'] = round(_number(cut, CUT_MIN, CUT_MAX, CUE_ERROR), 3)
    out['auto'] = _flag(value.get('auto'), False, CUE_ERROR)
    return out


def music_name(value):
    """True for a track path relative to data/sounds/music: 'file.mp3' or 'Mood folder/file.mp3' (one folder deep), with no
    '.' or '..' part, no ':' or '\\', no leading '/', no hidden part and an allowed extension ('lucid..mp3' is fine: only a
    whole '..' part climbs out). Existence and containment are checked where it is played (hype_sounds._music_path)."""
    if not isinstance(value, str) or not value or len(value) > 255 or ':' in value or '\\' in value:
        return False
    parts = value.split('/')
    if len(parts) > 2 or any(not p.strip() or p in ('.', '..') or p.startswith('.') or not p.isprintable() for p in parts):
        return False
    return value.lower().endswith(MUSIC_EXT)


def sound_name(value):
    """True for a sound path relative to data/sounds: '<pack>/<file>' (exactly one folder, so 'meme/Bruh (meme).wav' too),
    with the same rules as music_name: no '.' or '..' part, no ':' or '\\', no leading '/', no hidden or blank part, printable,
    an allowed extension. hype_sounds.library lists only names that pass; existence and containment are checked where it is played."""
    if not isinstance(value, str) or not value or len(value) > 255 or ':' in value or '\\' in value:
        return False
    parts = value.split('/')
    if len(parts) != 2 or any(not p.strip() or p in ('.', '..') or p.startswith('.') or not p.isprintable() for p in parts):
        return False
    return value.lower().endswith(SOUND_EXT)


def _music(value):
    message = 'Choose a music track from data/sounds/music, Auto or None.'
    if value in (None, ''):
        return 'auto'
    if value in ('auto', 'none'):
        return value
    if not music_name(value):
        raise ValueError(message)
    return value


def _caps(value):
    message = 'Check the saved captions for Hype edit.'
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(message)
    allowed = _CAPTION_BASE + tuple(caption_look.KEYS) + ('captions',)        # 'captions': whether they were on at all
    for key, item in value.items():
        if key not in allowed or not isinstance(item, (str, int, float, bool)):
            raise ValueError(message)
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError(message)
    return dict(value)


def _cues(value):
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError(CUE_ERROR)
    if len(value) > MAX_CUES:
        raise ValueError(f'Use at most {MAX_CUES} Hype effects on a clip.')
    return [cue(item) for item in value]


def _end(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(CUE_ERROR)
    text, emoji = value.get('text'), value.get('emoji')
    if text is not None and not isinstance(text, str):
        raise ValueError(CUE_ERROR)
    emoji = '' if emoji is None else emoji
    if emoji != '' and emoji not in EMOJI:
        raise ValueError(CUE_ERROR)
    return {'text': styling.text_field(text, 30, 'ending'), 'emoji': emoji}


def _stage(value):
    message = 'Check the stage directions.'
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 3:
        raise ValueError(message)
    out = []
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get('text'), str):
            raise ValueError(message)
        at = _number(item.get('at'), 0, MAX_AT, message)
        dur = item.get('dur')
        dur = STAGE_DEFAULT if dur is None else _number(dur, *STAGE_DUR, message)
        entry = {'at': at, 'dur': dur, 'text': styling.text_field(item['text'].replace('*', ''), 30, 'stage direction')}
        if item.get('up') is True:
            entry['up'] = True          # a story clip's time-jump card: drawn one line above the captions, which keep running
        out.append(entry)
    return out


def _music_vol(value):
    if value is None:
        return None
    return round(_number(value, 0, VOL_MAX, 'The music volume must be between 0 and 200 %.'), 3)


def _music_start(value):
    if value is None:
        return None
    return round(_number(value, 0, MAX_AT, 'The music start must be between 0 and 600 seconds.'), 2)


def _music_pts(value):
    """Music volume points [{at, vol}] sorted by time (the bed's volume runs in straight lines between them)."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > MAX_POINTS:
        raise ValueError(MUSIC_ERROR)
    out = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(MUSIC_ERROR)
        out.append({'at': round(_number(item.get('at'), 0, MAX_AT, MUSIC_ERROR), 3),
                    'vol': round(_number(item.get('vol'), 0, VOL_MAX, MUSIC_ERROR), 3)})
    return sorted(out, key=lambda q: q['at'])


def trim_points(points, shift, length):
    """Music volume points moved with a trim (like trim_cues): shifted by -shift, the ones now before 0 or past `length` dropped."""
    if not isinstance(points, list):
        return points
    out = []
    for q in points:
        if not isinstance(q, dict) or not isinstance(q.get('at'), (int, float)) or isinstance(q.get('at'), bool):
            out.append(q)
            continue
        at = round(float(q['at']) - float(shift), 3)
        if 0 <= at <= float(length):
            out.append({**q, 'at': at})
    return out


def _span(value):
    if value is None:
        return None
    span = _number(value, 0, MAX_AT, CUE_ERROR)
    if span <= 0:
        raise ValueError(CUE_ERROR)
    return span


def sanitize_ai(value):
    """The AI's / live session's picks, cleaned: {'emoji': {word: emoji} (≤ 8), 'stage': [text] (≤ 3), 'chat': [t] (≤ 10)}.
    Never raises; anything unusable is dropped."""
    out = {'emoji': {}, 'stage': [], 'chat': []}
    if not isinstance(value, dict):
        return out
    try:
        emoji = value.get('emoji')
        if isinstance(emoji, dict):
            for word, pick in emoji.items():
                core = ''.join(ch for ch in str(word).lower() if ch.isalnum())
                if core and isinstance(pick, str) and pick in EMOJI and len(out['emoji']) < 8:
                    out['emoji'][core] = pick
        stage = value.get('stage')
        if isinstance(stage, list):
            for text in stage:
                if isinstance(text, str) and len(out['stage']) < 3:
                    text = styling.text_field(text.replace('*', ''), 30, 'stage direction').upper()
                    if text:
                        out['stage'].append(text)
        chat = value.get('chat')
        if isinstance(chat, list):
            for t in chat:
                if not isinstance(t, bool) and isinstance(t, (int, float)) and math.isfinite(t) and t >= 0 and len(out['chat']) < 10:
                    out['chat'].append(float(t))
    except Exception:       # noqa: BLE001 - AI input must never stop an export
        return {'emoji': {}, 'stage': [], 'chat': []}
    return out


def settings(body):
    """Validated Hype settings, all keys filled (absent clip keys None), when `hype` is True; else None.
    The keys present are validated either way. Raises ValueError."""
    on = _flag(body.get('hype'), False, 'Hype edit must be on or off.')
    level = body.get('hype_level')
    level = 'medium' if level in (None, '') else level
    if level not in LEVELS:
        raise ValueError('Choose Light, Medium or Max for Hype edit.')
    famous = _flag(body.get('hype_famous'), False, '"Allow famous meme sounds" must be on or off.')
    music = _music(body.get('hype_music'))
    caps = _caps(body.get('hype_caps'))
    cues = _cues(body.get('hype_cues'))
    end = _end(body.get('hype_end'))
    stage = _stage(body.get('hype_stage'))
    span = _span(body.get('hype_span'))
    ai = sanitize_ai(body.get('hype_ai'))
    music_vol = _music_vol(body.get('hype_music_vol'))
    music_pts = _music_pts(body.get('hype_music_pts'))
    music_start = _music_start(body.get('hype_music_start'))
    if on is not True:
        return None
    return {'hype': True, 'hype_level': level, 'hype_famous': famous, 'hype_music': music, 'hype_caps': caps, 'hype_cues': cues,
            'hype_end': end, 'hype_stage': stage, 'hype_span': span, 'hype_ai': ai, 'hype_music_vol': music_vol,
            'hype_music_pts': music_pts, 'hype_music_start': music_start}


# ---------------------------------------------------------------------------------------------------------------------------
# Placement: where the effects go, the ending line and the stage directions. Pure and fast (≤ 0.5 s on a 180 s clip); the
# only inputs are the words, the loudness per 100 ms and the clip's piece cuts. No AI call happens here.

SPACING = {'light': 6.0, 'medium': 3.5, 'max': 2.5}
MIN_GAP = 1.2
LEAD = .6
SOUND_TAGS = {'zoom': ('zoomin', 'boom'), 'shake': ('bass', 'impact', 'boom'), 'flash': ('camera', 'flash'), 'speed': ('swish', 'whoosh'),
              'whoosh': ('whoosh', 'swish'), 'end': ('sting', 'ding')}
EMOJI_TAGS = {'😂': ('laugh', 'pop'), '💀': ('laugh', 'shock', 'pop'), '😭': ('laugh', 'wholesome', 'ding'), '❤️': ('wholesome', 'ding'),
              '🔥': ('hype', 'boom'), '🥹': ('wholesome', 'ding')}
END_LINES = {
    'funny': (('HE WAS NOT READY', '😂'), ('I CANNOT BREATHE', '💀'), ('WHY IS HE LIKE THIS', '😭')),
    'shock': (('NOBODY SAW THAT COMING', '💀'), ('HE DID NOT EXPECT THAT', '😭'), ('WAIT WHAT JUST HAPPENED', '🔥')),
    'wholesome': (('THIS MADE HIS DAY', '🥹'), ('PURE WHOLESOME ENERGY', '❤️'), ('WE LOVE TO SEE IT', '🥹')),
}
_DEFAULT_EMOJI = {'laugh': '😂', 'shock': '💀', 'wholesome': '🥹'}
_MOOD_OF = {'laugh': 'funny', 'shock': 'shock', 'wholesome': 'wholesome'}
_LAUGH = {'haha', 'hahaha', 'lol', 'lmao', 'lmfao', 'rofl', 'bro', 'bruh', 'dead', 'dying', 'hehe'}
_LAUGH_RX = re.compile(r'(?:ha){2,}h?|(?:he){2,}h?')
_SHOCK = {'omg', 'wtf', 'whoa', 'woah', 'sheesh'}
_SHOCK_PUNCT = {'what', 'wait', 'no', 'yo'}
_SHOCK_START = {('no', 'way'), ('oh', 'my'), ('what', 'the'), ('oh', 'no')}
_WHOLESOME = {'love', 'cute', 'aww', 'wholesome', 'thanks', 'thank', 'sweet', 'beautiful', 'proud', 'heart'}
_IMPACT = {'crash', 'boom', 'bang', 'explode', 'exploded', 'explosion', 'smash', 'slam', 'pow', 'bam', 'kaboom'}
_EDGE = '"\'()[]{}.,;:'


def _core(text):
    return ''.join(ch for ch in str(text or '').lower() if ch.isalnum())


def word_class(text, after=''):
    """'laugh' | 'shock' | 'wholesome' | 'impact' | None for one spoken word (`after` = the next word's text).
    Case-insensitive except an all-caps WHAT, which is an impact."""
    raw = str(text or '').strip().strip(_EDGE)
    core = _core(raw)
    if not core:
        return None
    if core in _LAUGH or _LAUGH_RX.fullmatch(core):
        return 'laugh'
    if core in _SHOCK or (core in _SHOCK_PUNCT and raw.endswith(('!', '?'))):
        return 'shock'
    if raw == 'WHAT':
        return 'impact'
    if (core, _core(after)) in _SHOCK_START:
        return 'shock'
    if core in _WHOLESOME or re.fullmatch(r'aw{2,}', core):
        return 'wholesome'
    if core in _IMPACT:
        return 'impact'
    return None


def _texts(words):
    return [str(w.get('text', '')) if isinstance(w, dict) else str(w) for w in (words or [])]


def mood(words):
    """'funny' / 'shock' / 'wholesome' by the most class words (laugh counts as funny; ties in that order); None without any."""
    counts = {'funny': 0, 'shock': 0, 'wholesome': 0}
    texts = _texts(words)
    for i, text in enumerate(texts):
        cls = word_class(text, texts[i + 1] if i + 1 < len(texts) else '')
        if cls in _MOOD_OF:
            counts[_MOOD_OF[cls]] += 1
    best = max(counts.values())
    return next(k for k in counts if counts[k] == best) if best else None


def _hash(value, count):
    return int(hashlib.sha1(str(value).encode('utf-8')).hexdigest(), 16) % count


def end_line(mood_name, seed):
    """{'text', 'emoji'} from END_LINES[mood] chosen by sha1(seed); None without a mood."""
    lines = END_LINES.get(mood_name) if isinstance(mood_name, str) else None
    if not lines:
        return None
    text, emoji = lines[_hash(seed, len(lines))]
    return {'text': text, 'emoji': emoji}


def read_loudness(src, start, dur):
    """dB per 100 ms (float32, length ceil(dur*10)) from a mono 8 kHz s16le FFmpeg pipe. Silence and any failure give -90."""
    try:
        n = max(0, math.ceil(round(float(dur) * 10, 6)))
    except (TypeError, ValueError, OverflowError):
        return np.zeros(0, np.float32)
    out = np.full(n, -90.0, np.float32)
    if not n:
        return out
    try:
        cmd = ['ffmpeg', '-v', 'error', '-ss', f'{max(0.0, float(start)):.3f}', '-t', f'{float(dur):.3f}', '-i', str(src),
               '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', 'pipe:1']
        pcm = np.frombuffer(subprocess.run(cmd, capture_output=True, timeout=300).stdout, dtype=np.int16).astype(np.float32)
        k = min(n, math.ceil(len(pcm) / 800))
        if k:
            blocks = np.zeros(k * 800, np.float32)
            blocks[:min(len(pcm), k * 800)] = pcm[:k * 800]
            rms = np.sqrt(np.mean(blocks.reshape(k, 800) ** 2, axis=1))
            db = 20 * np.log10(np.maximum(rms, 1e-9) / 32768.0)
            out[:k] = np.maximum(db, -90.0)
    except Exception:      # noqa: BLE001 - no loudness only means fewer peaks, never a failed export
        pass
    return out


def words_from(body, duration):
    """body['words'] parsed as start_export does (finite, 0 ≤ start < end ≤ duration + .1); anything else is skipped."""
    raw = body.get('words') if isinstance(body, dict) else None
    out = []
    if not isinstance(raw, list):
        return out
    for w in raw:
        try:
            a, z, text = float(w['start']), float(w['end']), str(w['text'])[:100]
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(a) and math.isfinite(z) and 0 <= a < z <= duration + .1:
            out.append({'start': a, 'end': z, 'text': text})
    return out


def piece_cuts(body):
    """The running boundaries between the clip's cut pieces (body['segments']), relative to the clip start: all but the last end."""
    segments = body.get('segments') if isinstance(body, dict) else None
    if not isinstance(segments, list):
        return []
    total, ends = 0.0, []
    try:
        for s in segments:
            a, b = float(s['start']), float(s['end'])
            if not (math.isfinite(a) and math.isfinite(b)) or b <= a:
                return []
            total += b - a
            ends.append(total)
        start = float(body.get('start') or 0)
    except (KeyError, TypeError, ValueError, OverflowError):
        return []
    return [round(t - start, 3) for t in ends[:-1] if t - start > 0]


def seed(body):
    return f"{body.get('id', '')}:{float(body.get('start') or 0):.2f}"


def target(duration, level):
    """How many cues (kept ones included) a clip of this length gets at this level; never more than MAX_CUES, so the
    placed cues always pass settings() again (Max on a clip over ~151 s would otherwise ask for more)."""
    return min(MAX_CUES, max(1, math.floor((float(duration) - LEAD) / SPACING[level])))


def place(words, loud, duration, level='medium', *, cuts=(), chat=(), emoji_map=None, keep=(), cam=False, seed='', lib=None,
          famous=False):
    """Automatic Hype cues for one clip (times relative to its start), sorted by time; every one has auto True.
    Peaks become one shake (the best) and zooms, reaction words emoji pops, impact words speed lines, cuts (or sudden rises)
    flashes, and whooshes fill up to the level's count. No two cues (kept ones included) are closer than MIN_GAP."""
    import hype_sounds
    duration = float(duration)
    loud = np.asarray(loud if loud is not None else [], dtype=np.float64)
    goal = target(duration, level)
    keep = [c for c in (keep or ()) if isinstance(c, dict)]
    emoji_map = emoji_map or {}
    words = [w for w in (words or []) if isinstance(w, dict)]
    texts = [str(w.get('text', '')) for w in words]
    starts = np.array([float(w['start']) for w in words], dtype=np.float64)
    order = np.argsort(starts, kind='stable')
    sorted_starts = starts[order]
    chat = np.array(sorted(float(t) for t in (chat or ())), dtype=np.float64)
    weights = {}

    def words_near(t, radius):
        lo = np.searchsorted(sorted_starts, t - radius - 1e-9, 'left')
        hi = np.searchsorted(sorted_starts, t + radius + 1e-9, 'right')
        return [int(j) for j in order[lo:hi]]

    def weight(i):
        if i not in weights:
            weights[i] = excite.word_weight(texts[i])
        return weights[i]

    cands = []          # (score, at, kind, extra)
    n = len(loud)
    peaks, peak_set = [], set()
    if n:
        base = float(np.median(loud))
        for i in np.nonzero(loud >= base + 6)[0]:
            i = int(i)
            lo = max(0, i - 5)
            if lo + int(np.argmax(loud[lo:i + 6])) != i:
                continue
            t = round(i / 10, 2)
            score = (float(loud[i]) - base) / 12 + .5 * max((weight(j) for j in words_near(t, .4)), default=0.0)
            if len(chat) and float(np.min(np.abs(chat - t))) <= 1.5 + 1e-9:
                score += .5
            peaks.append((score, t))
            peak_set.add(i)
        best = min(peaks, key=lambda p: (-p[0], p[1])) if peaks else None
        for score, t in peaks:
            if (score, t) == best:
                cands.append((score, t, 'shake', {}))
                continue
            # any word overlapping [t-.3, t+.3]: words start at most 30 s before (a caption word is never that long)
            face = cam and any(float(words[j]['start']) < t + .3 and float(words[j]['end']) > t - .3
                               for j in words_near(t - 15, 15.3 + 1e-6))
            cands.append((score, t, 'zoom', {'focus': 'face' if face else 'middle'}))
    peak_times = np.array([t for _, t in peaks], dtype=np.float64)
    for i, w in enumerate(words):
        cls = word_class(texts[i], texts[i + 1] if i + 1 < len(texts) else '')
        if cls is None:
            continue
        t = round(float(w['start']), 2)
        if cls == 'impact':
            cands.append((.9, t, 'speed', {}))
            continue
        near_peak = bool(len(peak_times)) and float(np.min(np.abs(peak_times - t))) <= .5 + 1e-9
        emoji = emoji_map.get(_core(texts[i]))
        cands.append((1.0 + (.3 if near_peak else 0), t, 'emoji', {'emoji': emoji if emoji in EMOJI else _DEFAULT_EMOJI[cls]}))
    cuts = [float(c) for c in (cuts or ())]
    for c in cuts:
        cands.append((.8, round(c, 2), 'flash', {}))
    rises = [int(i) + 3 for i in np.nonzero(loud[3:] - loud[:-3] >= 6)[0]] if n > 3 else []
    if not cuts:
        for i in rises:
            if loud[i] - loud[i - 3] >= 9 and i not in peak_set:
                cands.append((.6, round(i / 10, 2), 'flash', {}))

    taken = [float(c['at']) for c in keep if isinstance(c.get('at'), (int, float))]
    accepted = []

    def accept(pool):
        for score, at, kind, extra in sorted(pool, key=lambda c: (-c[0], c[1])):
            if len(accepted) + len(keep) >= goal:
                return
            if at < LEAD - 1e-9 or at + DUR[kind] > duration + 1e-9 or any(abs(at - o) < MIN_GAP - 1e-6 for o in taken):
                continue
            accepted.append((at, kind, extra))
            taken.append(at)

    accept(cands)
    if len(accepted) + len(keep) < goal:
        accept([(.3, round(i / 10, 2), 'whoosh', {}) for i in rises])

    accepted.sort(key=lambda c: c[0])
    accepted = vary(accepted)
    used = {c['sound'] for c in keep if isinstance(c.get('sound'), str) and not c['sound'].startswith('basic/')}
    basic = [e for e in (lib or []) if e.get('pack') == 'basic' or str(e.get('file', '')).startswith('basic/')]
    names = {e.get('file') for e in (lib or [])}
    heard = sorted((float(w['start']), str(w.get('text', ''))) for w in words if isinstance(w.get('start'), (int, float)))
    out, flashes, prev, last = [], 0, None, -math.inf
    for k, (at, kind, extra) in enumerate(accepted):
        cue_ = {'kind': kind, 'at': at, 'dur': DUR[kind], 'sound': None}
        if kind == 'flash':
            cue_['color'] = FLASH_COLOURS[flashes % len(FLASH_COLOURS)]
            flashes += 1
        cue_.update(extra)
        near = ' '.join(t for a, t in heard if at - MEME_REACH <= a <= at + MEME_REACH)
        meme = meme_for(near, famous, names, used) if kind != 'flash' else None
        if meme:                         # what is said there matches a meme: it fits, so it plays
            sound = meme
            used.add(meme)
            cue_['vol'] = MEME_VOL
        elif at - last >= SOUND_GAP.get(kind, 2.0):     # a plain whoosh / hit, and only with room around it
            sound = hype_sounds.pick(basic, SOUND_TAGS.get(kind) or EMOJI_TAGS.get(cue_.get('emoji'), ()), False, f'{seed}:{k}', used,
                                     avoid=prev)
        else:
            sound = None                 # too close to the last sound: the effect plays silent
        if sound:
            prev, last = sound, at
        cue_['sound'] = sound
        cue_['auto'] = True
        out.append(cue_)
    return out


# Meme sounds only where they fit: when the words said around the cue (MEME_REACH s each side) match the meme. Each meme once a clip.
MEME_REACH = 1.2
MEME_VOL = .8
SOUND_GAP = {'shake': 1.5, 'speed': 1.5, 'whoosh': 1.5, 'emoji': 1.5, 'zoom': 4.0, 'flash': 4.0}     # s since the last sound
MEME_WORDS = (
    (r"\bwasted\b|\b(?:i|we|he) died\b", 'meme/09-gta-5-wasted.wav'),
    (r"\bfbi\b|\bopen up\b", 'meme/05-fbi-open-up.wav'),
    (r"\bexplo(?:de|ded|des|sion)\b|\bkaboom\b|\bblew up\b", 'meme/22-explosion.wav'),
    (r"\bwhat happened\b", 'meme/23-hey-what-happened.wav'),
    (r"\bwho are you\b", 'meme/04-who-are-you.wav'),
    (r"\boh my god\b|\bomg\b|\boh my gosh\b", 'meme/12-oh-my-god-ninja.wav'),
    (r"\btoo easy\b|\bthat was easy\b|\bez\b", 'meme/21-easy.wav'),
    (r"\bjust do it\b", 'meme/15-just-do-it.wav'),
    (r"\bno no no\b|\bplease no\b|\bno+o+o+\b", 'meme/11-no-god-please-no.wav'),
    (r"\bpretty good\b", 'meme/16-hey-that-s-pretty-good.wav'),
    (r"\bshots? fired\b", 'meme/31-shots-fired.wav'),
    (r"\b(?:ha){3,}\b|\blmao\b|\blmfao\b|\bi'?m dying\b", 'meme/24-crowd-laughing.wav'),
    (r"\btaco bell\b", 'meme/07-taco-bell.wav'),
    (r"\bfalcon punch\b", 'meme/28-falcon-punch.wav'),
    (r"\bmario kart\b", 'meme/20-mario-kart-start.wav'),
    (r"\bgoat\b", 'meme/03-goat-scream.wav'),
    (r"\bdrum ?roll\b", 'meme/19-drum-roll.wav'),
    (r"\bfail(?:ed)?\b|\bi lost\b|\bwe lost\b", 'meme/32-titanic-flute-fail.wav'),
)
_MEME_RX = [(re.compile(rx, re.I), file) for rx, file in MEME_WORDS]


def meme_for(text, famous, available, used=()):
    """The meme sound whose words are said in `text` (MEME_WORDS, first match), or None: famous ones only with `famous`, only
    files in `available`, never one in `used`."""
    import hype_sounds
    for rx, file in _MEME_RX:
        if file in used or file not in available or not rx.search(text or ''):
            continue
        tags = hype_sounds.MEME.get(file.split('/', 1)[1])
        if tags and tags[1] and not famous:
            continue
        return file
    return None


RUN = ('zoom', 'speed', 'zoom', 'shake')         # back-to-back peak zooms take these kinds in turn


def vary(accepted):
    """[(at, kind, extra)] in time order with runs of zooms broken up: the n-th zoom in a row (no other cue between) becomes
    RUN[n % 4] - zoom, speed lines, zoom, shake - so a loud stretch is not one zoom after another. A zoom's focus is dropped when it
    turns into another kind."""
    out, run = [], 0
    for at, kind, extra in accepted:
        if kind != 'zoom':
            run = 0
            out.append((at, kind, extra))
            continue
        new = RUN[run % len(RUN)]
        run += 1
        out.append((at, new, extra if new == 'zoom' else {}))
    return out


def stage_times(texts, words, loud, duration):
    """Times for the stage directions: silent gaps ≥ 1 s between words (and at the clip's start and end) inside
    [LEAD, duration - .3], the loudest len(texts) of them, in time order: [{'at', 'dur', 'text'}]."""
    texts = [t for t in (texts or []) if isinstance(t, str) and t]
    if not texts:
        return []
    duration = float(duration)
    loud = np.asarray(loud if loud is not None else [], dtype=np.float64)
    spans = sorted((float(w['start']), float(w['end'])) for w in (words or []) if isinstance(w, dict))
    gaps, edge = [], 0.0
    for a, b in spans + [(duration, duration)]:
        gaps.append((edge, a))
        edge = max(edge, b)
    found = []
    for a, b in gaps:
        a, b = max(a, LEAD), min(b, duration - .3)
        if b - a < 1.0 - 1e-9:
            continue
        part = loud[int(a * 10):math.ceil(b * 10)]
        found.append((float(part.mean()) if len(part) else -90.0, a, b))
    chosen = sorted(sorted(found, key=lambda g: (-g[0], g[1]))[:len(texts)], key=lambda g: g[1])
    return [{'at': round(a + .15, 2), 'dur': round(min(2.0, b - a - .3), 2), 'text': text} for (_, a, b), text in zip(chosen, texts)]


FIT_MIN = .1


def fit(cues, duration):
    """Cues that end by `duration` (nothing runs into the ending card), manual ones included: a cue that would run past it is
    shortened when at least FIT_MIN s is left, else dropped."""
    out = []
    for c in cues or ():
        left = round(float(duration) - float(c['at']), 3)
        if c['at'] + c['dur'] <= duration + 1e-9:
            out.append(c)
        elif left >= FIT_MIN - 1e-9:
            out.append({**c, 'dur': left})
    return out


def trim_cues(cues, shift, length):
    """The saved cues of a clip trimmed to start `shift` s later (negative = earlier) and last `length` s: the owner's cues
    (auto false) move with the speech, and one that now falls before 0 or at/after `length` is dropped. Automatic cues stay as
    they are (the trim drops hype_span, so resolve places them again); anything that is not a cue is left for settings() to
    refuse."""
    if not isinstance(cues, list):
        return cues
    out = []
    for c in cues:
        if not isinstance(c, dict) or c.get('auto') is True:
            out.append(c)
            continue
        try:
            at = round(float(c['at']) - float(shift), 3)
        except (KeyError, TypeError, ValueError, OverflowError):
            out.append(c)
            continue
        if not math.isfinite(at) or 0 <= at < float(length):
            out.append({**c, 'at': at} if math.isfinite(at) else c)
    return out


def own_caps(old):
    """A clip's caption keys as hypedraw.js captionKeys saves them into hype_caps: CAPTION_KEYS without caption_y (set, not
    blank) and whether captions are on."""
    out = {}
    for k in _CAPTION_BASE + tuple(caption_look.KEYS):          # CAPTION_KEYS
        v = old.get(k)
        if k != 'caption_y' and isinstance(v, (str, int, float, bool)) and v != '' and not (isinstance(v, float) and not math.isfinite(v)):
            out[k] = v
    if isinstance(old.get('captions'), bool):
        out['captions'] = old['captions']
    return out


def keep_caps(settings, old):
    """hype_caps for one clip of a re-edit (every clip but the anchor, and the anchor when none was sent): the captions Hype
    edit gives back when it goes off are always the clip's own, never another clip's. A clip this Apply switches Hype on for
    gets its own caption keys from before; otherwise the hype_caps it had saved stay."""
    if settings.get('hype') is True and old.get('hype') is not True:
        settings['hype_caps'] = own_caps(old)
    elif isinstance(old.get('hype_caps'), dict):
        settings['hype_caps'] = dict(old['hype_caps'])
    else:
        settings.pop('hype_caps', None)


def resolve(hs, words, loud, duration, *, cuts=(), cam=False, seed='', data=None):
    """The clip's Hype parts {'hype_cues', 'hype_end', 'hype_stage', 'hype_span'} from validated settings `hs`. Cues placed for
    this very length are used as they are (an auto cue the owner deleted stays deleted); otherwise the manual cues stay and the
    automatic ones are placed again around them. Every cue ends by `duration` (fit)."""
    duration = float(duration)
    ai = hs.get('hype_ai') or {}
    given, span = hs.get('hype_cues'), hs.get('hype_span')
    if given is not None and span is not None and abs(float(span) - duration) <= .05:
        cues = [c for c in given if c['at'] < duration]
    else:
        keep = [c for c in (given or []) if not c.get('auto') and c['at'] < duration]
        lib = []
        if data is not None:
            import hype_sounds
            hype_sounds.ensure_basics(data)
            lib = hype_sounds.library(data)
        placed = place(words, loud, duration, hs.get('hype_level') or 'medium', cuts=cuts, chat=ai.get('chat') or (),
                       emoji_map=ai.get('emoji') or {}, keep=keep, cam=cam, seed=seed, lib=lib, famous=bool(hs.get('hype_famous')))
        cues = sorted(keep + placed, key=lambda c: c['at'])
    end, stage = hs.get('hype_end'), hs.get('hype_stage')
    return {'hype_cues': fit(cues, duration),
            'hype_end': end if end is not None else end_line(mood(words), seed),
            'hype_stage': stage if stage is not None else stage_times(ai.get('stage') or [], words, loud, duration),
            'hype_span': round(duration, 3)}


def music_for_clip(data, hs, words, seed):
    """The clip's music bed path (or None): hype_sounds.music_for with the clip's mood, so Auto picks from the mood's folders."""
    import hype_sounds
    return hype_sounds.music_for(data, hs.get('hype_music') or 'auto', seed, mood(words))


def card_on(parts, body):
    """True when the clip gets the ending card: a non-blank ending line and no loop ending."""
    end = (parts or {}).get('hype_end') or {}
    return bool(str(end.get('text') or '').strip()) and body.get('loop_end') is not True


def place_for_clip(data, file, level, famous, keep):
    """Hype parts placed again for a saved clip (the Editor), keeping the cues in `keep`. Raises ValueError for bad values,
    LookupError when the clip's video is missing (and reedit's HTTP errors for an unknown clip)."""
    from pathlib import Path
    import layouts
    import reedit
    data = Path(data)
    file = reedit.latest_file(data, file)
    record = reedit.read_record(data, file)
    saved = dict(record.get('settings') or {})
    source = record.get('source')
    if not isinstance(source, str) or not source.isalnum() or not (data / f'{source}.mp4').is_file():
        raise LookupError('The saved video of this clip is missing.')
    try:
        start, end = float(saved.get('start') or 0), float(saved.get('end'))
    except (TypeError, ValueError, OverflowError):
        raise ValueError('This clip has no valid start and end.') from None
    duration = end - start
    if not (math.isfinite(duration) and duration > 0):
        raise ValueError('This clip has no valid start and end.')
    hs = settings({**{k: saved[k] for k in KEYS if k in saved}, 'hype': True, 'hype_cues': keep, 'hype_span': None,
                   'hype_level': level, 'hype_famous': famous})
    words = words_from({'words': reedit.saved_words(data, file, record)}, duration)
    try:
        layers = layouts.geometry(saved.get('layout', 'stack'), saved.get('top', .32))['layers']
        cam = any(layer.get('source') == 'cam' for layer in layers)
    except (ValueError, TypeError):
        cam = False
    return resolve(hs, words, read_loudness(data / f'{source}.mp4', start, duration), duration, cuts=piece_cuts(saved), cam=cam,
                   seed=seed(saved), data=data)


def attach(app, data):
    from fastapi import HTTPException

    @app.post('/hype/place')
    def hype_place(b: dict):
        try:
            return place_for_clip(data, b.get('file'), b.get('hype_level'), b.get('hype_famous'), b.get('keep'))
        except ValueError as e:
            raise HTTPException(400, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))
