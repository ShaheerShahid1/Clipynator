"""Hype edit: setting keys and validation (punch zooms, shakes, flashes, speed lines, emoji pops, cue sounds, music bed,
ending card and stage directions). With `hype` absent or false nothing here changes an export; the keys are still validated."""
import math
import re

import caption_look
import styling

STYLE_KEYS = ('hype', 'hype_level', 'hype_famous', 'hype_music', 'hype_caps')        # saved in creator styles too
CLIP_KEYS = ('hype_cues', 'hype_end', 'hype_stage', 'hype_span', 'hype_ai')         # one clip's edit only
KEYS = STYLE_KEYS + CLIP_KEYS
LEVELS = ('light', 'medium', 'max')
KINDS = ('zoom', 'shake', 'flash', 'speed', 'emoji', 'whoosh')
EMOJI = ('😂', '💀', '😭', '❤️', '🔥', '🥹')
FLASH_COLOURS = ('#FFFFFF', '#FFE600', '#FF3B3B')
FOCUS = ('face', 'middle')
DUR = {'zoom': .87, 'shake': .4, 'flash': .15, 'speed': .35, 'emoji': .9, 'whoosh': .4}
END_CARD = 1.2
MAX_CUES = 60
MUSIC_EXT = ('.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac')
SOUND_EXT = ('.wav', '.mp3', '.ogg', '.m4a', '.flac')
_CAPTION_BASE = ('caption_style', 'caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline',
                 'caption_max_words', 'caption_y')
MAX_AT = 600.0          # longest clip (app.source_range)
STAGE_DUR = (.5, 4.0)
STAGE_DEFAULT = 2.0

CUE_ERROR = 'Check the Hype effects: one of them is not valid.'
_NAME = re.compile(r'[\w\- .]+')
_SOUND = re.compile(r'[\w\- .]+/[\w\- .]+')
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


def _file_name(value):
    return isinstance(value, str) and bool(_NAME.fullmatch(value)) and '..' not in value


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
    elif not (isinstance(sound, str) and _SOUND.fullmatch(sound) and '..' not in sound and sound.lower().endswith(SOUND_EXT)):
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
    out['auto'] = _flag(value.get('auto'), False, CUE_ERROR)
    return out


def _music(value):
    message = 'Choose a music track from data/sounds/music, Auto or None.'
    if value in (None, ''):
        return 'auto'
    if value in ('auto', 'none'):
        return value
    if not _file_name(value) or value.startswith('.') or not value.lower().endswith(MUSIC_EXT):
        raise ValueError(message)
    return value


def _caps(value):
    message = 'Check the saved captions for Hype edit.'
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(message)
    allowed = _CAPTION_BASE + tuple(caption_look.KEYS)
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
        out.append({'at': at, 'dur': dur, 'text': styling.text_field(item['text'].replace('*', ''), 30, 'stage direction')})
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
    if on is not True:
        return None
    return {'hype': True, 'hype_level': level, 'hype_famous': famous, 'hype_music': music, 'hype_caps': caps, 'hype_cues': cues,
            'hype_end': end, 'hype_stage': stage, 'hype_span': span, 'hype_ai': ai}
