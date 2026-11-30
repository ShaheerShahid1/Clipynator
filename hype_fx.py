"""Hype edit effects: the effect maths (punch zoom, shake, emoji pop envelopes, emoji box) and the cached Pillow layers
(emoji pop, speed lines, ending card).

The maths are pure and ported 1:1 to the Editor's JavaScript (hypedraw.js). Every layer is drawn once per look and kept
in data/hype_cache (qtrle .mov with alpha, or a .png for the card), named by the sha1 of what it shows."""
import hashlib
import json
import math
import os
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import frames
import headings
import hype

VERSION = 1                     # bump when a drawing changes: old cached layers are then never reused
ZOOM = .18                      # punch zoom: 1 -> 1.18
SHAKE_ZOOM = 1.06               # the zoom held while a shake runs (so its moves never show an edge)
SHAKE_AMP = .025                # shake dx amplitude, times the output width (dy: .015)
FLASH_ALPHA = .45
CARD_DIM = .55                  # ending card: luma x .55, chroma x .5
CARD_SAT = .5
ACCENT = '#FFE600'
STREAKS = 28                    # speed lines per frame
EMOJI_FILL = 1.0                # the emoji's larger side at pop scale 1, times the emoji box
EMOJI_PAD = .125                # the pop layer reaches this share of the box past each side: the 1.2 overshoot is never cut
SPEED_RED = (0xFF, 0x2B, 0x2B)  # speed lines: red needles (#FF2B2B) ...
SPEED_CORE = .45                # ... with a white core this share of the needle's width ...
SPEED_CORE_ALPHA = .85          # ... at this strength
CARD_EMOJI = .16                # ending card: the emoji's larger side, times W, above the line ...
CARD_GAP = .02                  # ... with this gap (times W) between it and the line
_ACCENT_RGB = (0xFF, 0xE6, 0x00)


# ---------- maths (ported 1:1 to JavaScript)
def _span(c):
    """How long a zoom / shake cue's curve runs: its own length, never longer than the curve (DUR)."""
    return min(float(c.get('dur', hype.DUR[c['kind']])), hype.DUR[c['kind']])


def _zoom_curve(u):
    """Punch zoom u s after the cue: sine up to 1.18 by .12 s, held to .62 s, cosine back to 1 at .87 s."""
    if u <= .12:
        return 1 + ZOOM * math.sin(math.pi / 2 * u / .12)
    if u <= .62:
        return 1 + ZOOM
    return 1 + ZOOM * (1 + math.cos(math.pi * (u - .62) / .25)) / 2


def zoom_value(cues, t):
    """The frame's zoom at clip time t: the largest of every zoom cue's curve and 1.06 inside a shake span, else 1.
    A cue covers [at, at + span): its start included, its end not (1e-9 s early, so float noise at the end is out)."""
    z = 1.0
    for c in cues or ():
        kind = c.get('kind')
        if kind not in ('zoom', 'shake'):
            continue
        u = t - c['at']
        if 0 <= u < _span(c) - 1e-9:
            z = max(z, _zoom_curve(u) if kind == 'zoom' else SHAKE_ZOOM)
    return z


def shake_offset(cues, t, W):
    """(dx, dy) output px of the shake at clip time t: summed over the shake cues covering t, (0, 0) outside them."""
    dx = dy = 0
    for c in cues or ():
        if c.get('kind') != 'shake':
            continue
        u = t - c['at']
        if 0 <= u < _span(c) - 1e-9:
            fall = 1 - u / .4
            dx += SHAKE_AMP * W * math.sin(2 * math.pi * 14 * u) * fall
            dy += .015 * W * math.sin(2 * math.pi * 11 * u) * fall
    return dx, dy


def pop_scale(t):
    """Emoji scale t s after it appears: 0 -> 1.2 (sine, at .18 s) -> 1.0 (linear, at .30 s)."""
    if t <= 0:
        return 0.0
    if t <= .18:
        return 1.2 * math.sin(math.pi / 2 * t / .18)
    if t <= .30:
        return 1.2 - .2 * (t - .18) / .12
    return 1.0


def emoji_alpha(t):
    """Emoji opacity t s after it appears: 1 until .75 s, then linear to 0 at .9 s; 0 outside."""
    if t < 0 or t >= .9:
        return 0.0
    if t <= .75:
        return 1.0
    return (.9 - t) / .15


def _round(v):
    """Round half up (JavaScript Math.round), not Python's half to even."""
    return math.floor(v + .5)


def emoji_box(caption_y, W, H, n):
    """(x, y, size): top-left and side of the n-th emoji pop's square in output px. Even n left (.32 W), odd n right
    (.62 W); high up (.20 H) unless the captions sit within .12 H of there, then low (.68 H)."""
    size = _round(.2 * W)
    cx = (.32 if n % 2 == 0 else .62) * W
    cy = .68 * H if abs(.20 * H - caption_y) < .12 * H else .20 * H
    return _round(cx - size / 2), _round(cy - size / 2), size


def _count(seconds, fps):
    # the rounding stops .9 * 30 = 27.000000000000004 from adding a frame
    return math.ceil(round(seconds * fps, 6))


# ---------- emoji pop
@lru_cache(maxsize=32)
def _glyph_at(font_path, emoji, px):
    text = ''.join(ch for ch in str(emoji) if ord(ch) not in (0x200D, 0xFE0F))
    if not text.strip():
        return None
    big = max(96, px)
    try:
        font = frames._font(Path(font_path), big)
        canvas = Image.new('RGBA', (big * (len(text) + 2), big * 2), (0, 0, 0, 0))
        ImageDraw.Draw(canvas).text((big // 2, big), text, font=font, anchor='lm', embedded_color=True)
    except Exception:           # noqa: BLE001 - an emoji the font cannot draw: no layer
        return None
    bbox = canvas.getchannel('A').getbbox()
    if bbox is None:
        return None
    im = canvas.crop(bbox).convert('RGBa')
    scale = px / max(im.size)
    return im.resize((max(1, _round(im.width * scale)), max(1, _round(im.height * scale))), Image.LANCZOS)


def _glyph(emoji, px):
    """The emoji drawn in colour (frames.EMOJI), cropped to its pixels, its larger side px: premultiplied RGBa, or None
    when the emoji font is missing or cannot draw it."""
    if px < 1 or not frames.EMOJI.exists():
        return None
    return _glyph_at(str(frames.EMOJI), emoji, int(px))


def _fade(img, alpha):
    """A premultiplied (RGBa) image with every channel times alpha."""
    if alpha >= 1:
        return img
    lut = [_round(v * alpha) for v in range(256)]
    return img.point(lut * 4)


def emoji_pad(size):
    """How far the emoji pop layer reaches past each side of its emoji box (px)."""
    return math.ceil(EMOJI_PAD * size)


def emoji_frames(emoji, size, fps):
    """The emoji pop as RGBA frames (frame i at i / fps, .9 s) of side size + 2 * emoji_pad(size), centred on the emoji
    box (overlay it at emoji_box x, y minus emoji_pad): the emoji (larger side `size` at rest) drawn once, then per frame
    scaled by pop_scale about the centre and faded by emoji_alpha. The 1.2 overshoot fits. None when the emoji font is
    missing."""
    size = int(size)
    side = size + 2 * emoji_pad(size)
    sprite = _glyph(emoji, math.ceil(EMOJI_FILL * 1.2 * size))      # drawn at the overshoot size: only ever scaled down
    if sprite is None:
        return None
    out = []
    for i in range(_count(hype.DUR['emoji'], fps)):
        t = i / fps
        s, a = pop_scale(t) / 1.2, emoji_alpha(t)
        im = Image.new('RGBA', (side, side), (0, 0, 0, 0))
        w, h = _round(sprite.width * s), _round(sprite.height * s)
        if w >= 1 and h >= 1 and a > 0:
            part = _fade(sprite.resize((w, h), Image.LANCZOS), a).convert('RGBA')
            frames._composite(im, part, _round((side - w) / 2), _round((side - h) / 2))
        out.append(im)
    return out


# ---------- speed lines
def _rng(seed):
    """mulberry32: a tiny seeded generator of floats in [0, 1), the same numbers as its JavaScript form."""
    a = seed & 0xFFFFFFFF
    M = 0xFFFFFFFF

    def rnd():
        nonlocal a
        a = (a + 0x6D2B79F5) & M
        t = ((a ^ (a >> 15)) * (a | 1)) & M
        t = ((t + (((t ^ (t >> 7)) * (t | 61)) & M)) & M) ^ t
        return ((t ^ (t >> 14)) & M) / 4294967296
    return rnd


def streaks(W, H, variant, i):
    """Frame i's speed lines: [(angle rad, tip radius px, half width px at the frame edge, edge distance px)] for STREAKS
    needles. The base angles, widths and depths are seeded by `variant`; each frame jitters angle and depth (a flicker).
    The tips stay outside the clear centre circle of radius .28 min(W, H)."""
    base, frame = _rng(1013 + 7919 * int(variant)), _rng(1013 + 7919 * int(variant) + 104729 * (i + 1))
    m, clear = min(W, H), .28 * min(W, H)
    out = []
    for k in range(STREAKS):
        theta = 2 * math.pi * (k + .15 + .7 * base()) / STREAKS
        half = (.004 + .007 * base()) * m
        depth = .22 + .38 * base()
        theta += (frame() - .5) * .5 * 2 * math.pi / STREAKS
        depth *= .75 + .5 * frame()
        c, s = abs(math.cos(theta)), abs(math.sin(theta))
        edge = min(W / 2 / c if c > 1e-9 else math.inf, H / 2 / s if s > 1e-9 else math.inf)
        out.append((theta % (2 * math.pi), max(clear + 2, edge * (1 - depth)), half, edge))
    return out


_BINS = 8192


def speed_frames(W, H, fps, variant):
    """.35 s of full-frame RGBA speed lines: red (SPEED_RED) needles with a white core from the edges inward, sharp at
    the tip and widening to the edge, a clear centre circle of radius .28 min(W, H); the last 30 % fades out."""
    W, H = int(W), int(H)
    X = np.arange(W, dtype=np.float32)[None, :] + .5 - W / 2
    Y = np.arange(H, dtype=np.float32)[:, None] + .5 - H / 2
    R = np.hypot(X, Y)
    bins = ((np.arctan2(Y, X) % (2 * math.pi)) * (_BINS / (2 * math.pi))).astype(np.intp) % _BINS
    phi = (np.arange(_BINS) + .5) * (2 * math.pi / _BINS)
    n = _count(hype.DUR['speed'], fps)
    out = []
    for i in range(n):
        p = (i / fps) / hype.DUR['speed']
        fade = min(1.0, max(0.0, (1 - p) / .3))
        lines = streaks(W, H, variant, i)
        ang = np.array([a for a, _, _, _ in lines])
        d = np.abs((phi[None, :] - ang[:, None] + math.pi) % (2 * math.pi) - math.pi)      # (STREAKS, bins)
        near = np.argmin(d, 0)
        dphi = d[near, np.arange(_BINS)].astype(np.float32)
        tip = np.array([t for _, t, _, _ in lines], np.float32)[near]
        slope = np.array([h / max(1.0, e - t) for _, t, h, e in lines], np.float32)[near]
        tb = tip[bins]
        sb, db, inside = slope[bins] * (R - tb), R * dphi[bins], R > tb
        cov = np.clip(sb - db + .5, 0, 1) * inside
        core = np.minimum(np.clip(SPEED_CORE * sb - db + .5, 0, 1) * inside * SPEED_CORE_ALPHA, cov)
        white = core / np.maximum(cov, 1e-6)                # white over red: the share of white in the straight colour
        a = np.empty((H, W, 4), np.uint8)
        for c in range(3):
            a[..., c] = (SPEED_RED[c] + (255 - SPEED_RED[c]) * white + .5).astype(np.uint8)
        a[..., 3] = (cov * (255 * fade) + .5).astype(np.uint8)
        out.append(Image.fromarray(a, 'RGBA'))
    return out


# ---------- ending card
def _fit(words, W):
    """Poppins Black at .085 W, shrunk x .92 until the words wrap into <= 2 lines no wider than .84 W."""
    size, width = .085 * W, .84 * W
    for _ in range(40):
        b = headings._block(words, size, 0, width)
        if len(b.lines) <= 2 and max(b.widths, default=0) <= width:
            break
        size *= .92
    return b


def card_image(text, emoji, W, H):
    """The ending card's full-frame RGBA layer: the line upper case in Poppins Black, white with the accent word in
    ACCENT and a black stroke, centred at .45 H, and the emoji (CARD_EMOJI W) above it. None for blank or undrawable text
    (or text that draws nothing); the emoji is left out when the emoji font is missing."""
    W, H = int(W), int(H)
    text = headings.clean(text).upper()
    if not text.strip() or not headings.drawable(text):
        return None
    words = text.split()
    b = _fit(words, W)
    accents = headings.accent_index(words, '')
    lh = 1.08 * b.size
    text_h = len(b.lines) * lh
    y0 = .45 * H - text_h / 2
    stroke_w = max(2, _round(.006 * W))
    stroke, fill = Image.new('L', (W, H)), {'white': Image.new('L', (W, H)), 'accent': Image.new('L', (W, H))}
    ds = ImageDraw.Draw(stroke)
    df = {key: ImageDraw.Draw(m) for key, m in fill.items()}
    placed = list(headings._placed(b, y0, lambda lw: W / 2 - lw / 2))
    for _, i, x, base in placed:
        d = df['accent' if i in accents else 'white']
        for font, part, emo, adv in b.runs[i]:
            if not emo:
                ds.text((x, base), part, font=font, fill=255, anchor='ls', stroke_width=stroke_w, stroke_fill=255)
                d.text((x, base), part, font=font, fill=255, anchor='ls')
            x += adv
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    headings._paint(img, stroke, (0, 0, 0))
    headings._paint(img, fill['white'], (255, 255, 255))
    headings._paint(img, fill['accent'], _ACCENT_RGB)
    for _, i, x, base in placed:
        headings._emoji(img, b.runs[i], (x, base), 0)
    if img.getchannel('A').getbbox() is None:
        return None
    glyph = _glyph(emoji, _round(CARD_EMOJI * W)) if emoji else None
    if glyph is not None:
        top = max(0, y0 - CARD_GAP * W - glyph.height)
        frames._composite(img, glyph.convert('RGBA'), _round(W / 2 - glyph.width / 2), _round(top))
    return img



# ---------- the cache
def _key(kind, *params, fps=None):
    blob = [VERSION, kind, *params] + ([round(float(fps), 4)] if fps is not None else [])
    return hashlib.sha1(json.dumps(blob).encode('utf-8')).hexdigest()


def _hit(data, name):
    """The cached layer's path (its mtime touched, so pruning keeps it) or None."""
    path = Path(data) / 'hype_cache' / name
    if not path.is_file():
        return None
    try:
        os.utime(path)
    except OSError:
        pass
    return str(path)


def _store(data, name, write):
    """Write the layer through a temp file, os.replace it into data/hype_cache, prune the folder: its path."""
    folder = Path(data) / 'hype_cache'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.{threading.get_ident()}.part')
    try:
        write(tmp)
        try:
            os.replace(tmp, path)
        except OSError:         # Windows: another export wrote this layer first and its ffmpeg has it open; use that one
            if not path.is_file():
                raise
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    frames.prune(folder, keep=path)
    return str(path)


def _clip(frames_, fps):
    def write(tmp):
        try:
            frames._encode(frames_, fps, tmp)
        except RuntimeError as error:               # frames words it for the facecam frame
            detail = str(error).split(': ', 1)[1] if ': ' in str(error) else ''
            raise RuntimeError('Could not write the Hype effect clip' + (': ' + detail if detail else '.')) from error
    return write


def render_emoji(emoji, size, fps, data):
    """The cached emoji pop clip (.mov, qtrle with alpha), or None when the emoji font is missing."""
    name = _key('emoji', emoji, int(size), fps=fps) + '.mov'
    path = _hit(data, name)
    if path:
        return path
    drawn = emoji_frames(emoji, size, fps)
    return None if drawn is None else _store(data, name, _clip(drawn, fps))


def render_speed(W, H, fps, variant, data):
    """The cached speed-line clip (.mov, qtrle with alpha)."""
    name = _key('speed', int(W), int(H), int(variant), fps=fps) + '.mov'
    return _hit(data, name) or _store(data, name, _clip(speed_frames(W, H, fps, variant), fps))


def render_card(text, emoji, W, H, data):
    """The cached ending card (.png), or None when the line cannot be drawn."""
    name = _key('card', headings.clean(text).upper(), emoji or '', int(W), int(H)) + '.png'
    path = _hit(data, name)
    if path:
        return path
    img = card_image(text, emoji, W, H)
    return None if img is None else _store(data, name, lambda tmp: img.save(tmp, 'PNG'))


# ---------- the export graph (FFmpeg)
ENHANCE = 'eq=saturation=1.15:contrast=1.06,unsharp=5:5:0.6:5:5:0.0'
DENOISE = 'hqdn3d=1.5:1.5:6:6'          # sources of 720p and less
_EDGE = 1e-6        # gates open/close this early: FFmpeg's frame time (pts * 1/fps) can sit an ulp below Python's n / fps


def enhance_filter(src_height):
    """The Enhance look (a little saturation, contrast and sharpness), plus a light denoise for sources of 720p and less."""
    return ENHANCE + (',' + DENOISE if src_height and int(src_height) <= 720 else '')


def _n(v):
    """A number for an FFmpeg expression: 6 decimals at most, no trailing zeros."""
    s = f'{float(v):.6f}'.rstrip('0').rstrip('.')
    return '0' if s in ('', '-0') else s


def _gate(var, a, b):
    """FFmpeg expression: 1 while a <= var < b, else 0 (end-exclusive like zoom_value; never between(), which includes b)."""
    return f'gte({var},{_n(a - _EDGE)})*lt({var},{_n(b - _EDGE)})'


def _moves(cues):
    return [c for c in cues or () if c.get('kind') in ('zoom', 'shake')]


def _zoom_term(c):
    a = float(c['at'])
    u = f'(it-{_n(a)})'
    if c['kind'] == 'shake':
        body = _n(SHAKE_ZOOM)
    else:
        body = (f'if(lte({u},0.12),1+{_n(ZOOM)}*sin(PI/2*{u}/0.12),if(lte({u},0.62),{_n(1 + ZOOM)},'
                f'1+{_n(ZOOM)}*(1+cos(PI*({u}-0.62)/0.25))/2))')
    return f'{_gate("it", a, a + _span(c))}*{body}'


def zoom_expr(cues):
    """zoompan's z: zoom_value as an FFmpeg expression in `it` (the input frame's time). Each zoom / shake cue is a term gated
    to [at, at + span); they combine with max, so the zoom is 1 outside every cue."""
    expr = '1'
    for c in reversed(_moves(cues)):
        expr = f'max({_zoom_term(c)},{expr})'
    return expr


def _shake_sum(cues, amp, freq):
    """shake_offset on one axis as an FFmpeg expression in `it` (amp times the frame width iw), '' without shakes."""
    terms = []
    for c in _moves(cues):
        if c['kind'] != 'shake':
            continue
        a = float(c['at'])
        u = f'(it-{_n(a)})'
        terms.append(f'{_gate("it", a, a + _span(c))}*{_n(amp)}*iw*sin(2*PI*{freq}*{u})*(1-{u}/0.4)')
    return '+'.join(terms)


def _focus_expr(cues, axis, focus):
    """focus_point on one axis: the cam centre while a face zoom runs (when there is a cam), else the frame centre."""
    centre = 'iw/2' if axis == 0 else 'ih/2'
    faces = [c for c in _moves(cues) if c['kind'] == 'zoom' and c.get('focus') == 'face']
    if focus is None or not faces:
        return centre
    gates = '+'.join(_gate('it', float(c['at']), float(c['at']) + _span(c)) for c in faces)
    return f'if({gates},{_n(focus[axis])},{centre})'


def _window_expr(cues, axis, focus, amp, freq):
    f = _focus_expr(cues, axis, focus)
    side = 'iw' if axis == 0 else 'ih'
    shake = _shake_sum(cues, amp, freq)
    return f'clip({f}-{f}/zoom{"+" + shake if shake else ""},0,{side}-{side}/zoom)'


def x_expr(cues, W, focus):
    """zoompan's x: the window's left edge fx - fx / zoom + dx, clamped into the frame (window's x)."""
    return _window_expr(cues, 0, focus, SHAKE_AMP, 14)


def y_expr(cues, H, focus):
    """zoompan's y: the window's top edge fy - fy / zoom + dy, clamped into the frame (window's y)."""
    return _window_expr(cues, 1, focus, .015, 11)


def focus_point(cues, t, W, H, focus):
    """The point the zoom keeps still at clip time t: `focus` (the cam centre, or None) while a face zoom runs, else the
    frame centre."""
    if focus is not None:
        for c in _moves(cues):
            if c['kind'] == 'zoom' and c.get('focus') == 'face' and 0 <= t - c['at'] < _span(c) - 1e-9:
                return float(focus[0]), float(focus[1])
    return W / 2, H / 2


def window(cues, t, W, H, focus):
    """(x, y, zoom): the part of the frame shown at clip time t, (W / zoom) x (H / zoom) from (x, y), in output px. The corner
    keeps the focal point still (f - f / zoom), plus the shake offset, clamped into the frame. (FFmpeg's zoompan cuts the
    window at whole pixels.)"""
    z = zoom_value(cues, t)
    fx, fy = focus_point(cues, t, W, H, focus)
    dx, dy = shake_offset(cues, t, W)
    x = min(max(fx - fx / z + dx, 0.0), W - W / z)
    y = min(max(fy - fy / z + dy, 0.0), H - H / z)
    return x, y, z


def _spans(cues, kind):
    """The merged [start, end) spans of this kind's cues, in time order."""
    out = []
    for a, b in sorted((float(c['at']), float(c['at']) + _span(c)) for c in cues or () if c.get('kind') == kind):
        if out and a <= out[-1][1] + 1e-9:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _blur_graph(src, dst, spans):
    """[src] -> [dst] with tmix=frames=3 inside the shake spans only: the stream is cut at the span edges (trim), the spans
    blurred and the pieces joined again (concat). Not tmix's own enable=, which hands frames out of order (while off it
    passes the frame two behind), and not a blurred copy overlaid back, which costs ~3 s on a 60 s clip."""
    cuts = [0.0]
    for a, b in spans:
        cuts += [a, b]
    pieces = [(cuts[i], cuts[i + 1] if i + 1 < len(cuts) else None, i % 2 == 1) for i in range(len(cuts))]
    pieces = [p for p in pieces if p[1] is None or p[1] - p[0] > 1e-6]
    parts = [f'{src}split={len(pieces)}' + ''.join(f'[hvs{i}]' for i in range(len(pieces)))]     # hys / hyc: hype_sounds' labels
    for i, (a, b, blur) in enumerate(pieces):
        edges = ':'.join(x for x in (f'start={_n(a)}' if a > 0 else '', f'end={_n(b)}' if b is not None else '') if x)
        parts.append(f'[hvs{i}]trim={edges},setpts=PTS-STARTPTS{",tmix=frames=3" if blur else ""}[hvc{i}]')
    parts.append(''.join(f'[hvc{i}]' for i in range(len(pieces))) + f'concat=n={len(pieces)}:v=1:a=0{dst}')
    return ';'.join(parts)


def _colour(hex_):
    return '0x' + str(hex_).lstrip('#').upper()


def video_graph(g, cues, *, W, H, fps, focus, caption_y, src_height, data, add_input):
    """Chain the Hype video effects onto the last [base] of graph g (W x H), ending in [base] again: Enhance, the punch zooms
    and shakes (zoompan), motion blur in the shakes, the colour flashes, then the emoji pops and speed lines (cached layers;
    the n-th emoji / speed cue of the clip uses emoji_box n / variant n % 3). `focus` is the cam centre (output px) or None;
    `add_input` adds an ffmpeg input and returns its number."""
    cues = list(cues or ())
    head, tail = g.rsplit('[base]', 1)
    out = [head + '[hybase]' + tail]
    chain = [enhance_filter(src_height)]
    moves = _moves(cues)
    if moves:
        chain.append(f"fps={fps},zoompan=z='{zoom_expr(moves)}':x='{x_expr(moves, W, focus)}':y='{y_expr(moves, H, focus)}'"
                     f':d=1:s={W}x{H}:fps={fps}')
    flashes = []
    for colour in dict.fromkeys(c.get('color') or hype.FLASH_COLOURS[0] for c in cues if c.get('kind') == 'flash'):
        on = '+'.join(_gate('t', float(c['at']), float(c['at']) + min(float(c['dur']), hype.DUR['flash']))
                      for c in cues if c.get('kind') == 'flash' and (c.get('color') or hype.FLASH_COLOURS[0]) == colour)
        flashes.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={_colour(colour)}@{_n(FLASH_ALPHA)}:t=fill:enable='{on}'")
    shakes = _spans(cues, 'shake')
    if shakes:
        out += ['[hybase]' + ','.join(chain) + '[hymv]', _blur_graph('[hymv]', '[hyblur]', shakes)]
        label = '[hyblur]'
        if flashes:
            out.append(label + ','.join(flashes) + '[hyfx]')
            label = '[hyfx]'
    else:
        out.append('[hybase]' + ','.join(chain + flashes) + '[hyfx]')
        label = '[hyfx]'
    counts, n = {'emoji': 0, 'speed': 0}, 0
    for c in sorted((c for c in cues if c.get('kind') in counts), key=lambda c: float(c['at'])):
        kind, at = c['kind'], float(c['at'])
        k = counts[kind]
        counts[kind] += 1
        if kind == 'emoji':
            x, y, size = emoji_box(caption_y, W, H, k)
            layer = render_emoji(c.get('emoji') or hype.EMOJI[0], size, fps, data)
            pad = emoji_pad(size)
            x, y = x - pad, y - pad
        else:
            layer = render_speed(W, H, fps, k % 3, data)
            x = y = 0
        if layer is None:
            continue
        i = add_input(['-i', str(layer)])
        on = _gate('t', at, at + min(float(c['dur']), hype.DUR[kind]))
        out.append(f'[{i}:v]format=rgba,setpts=PTS-STARTPTS+{at:.3f}/TB[hyl{n}]')
        out.append(f"{label}[hyl{n}]overlay={x}:{y}:eof_action=pass:enable='{on}'[hyo{n}]")
        label = f'[hyo{n}]'
        n += 1
    out.append(f'{label}null[base]')
    return ';'.join(out)


def end_graph(g, text, emoji, W, H, fps, dur, data, add_input):
    """Chain the ending card onto the last [base] of g (a clip of dur s): the last frame frozen for END_CARD s (tpad), its
    luma x .55 and chroma x .5 (lutyuv), and the card layer faded in over it. g unchanged when the line cannot be drawn."""
    card = render_card(text, emoji, W, H, data)
    if card is None:
        return g
    head, tail = g.rsplit('[base]', 1)
    # The card image is read for the card's 1.2 s only and moved to the clip's end (setpts), like the emoji layers: looping
    # the PNG from 0 s decodes and fades a full-frame image on every frame of the clip (~4 s on a 60 s 1080p export).
    i = add_input(['-loop', '1', '-framerate', str(fps), '-t', f'{hype.END_CARD:.3f}', '-i', str(card)])
    on = f"enable='gte(t,{dur:.3f})'"
    return (head + '[hyend]' + tail +
            f';[hyend]format=yuv420p,tpad=stop_mode=clone:stop_duration={hype.END_CARD:.3f},'
            f"lutyuv=y='val*{_n(CARD_DIM)}':u='128+(val-128)*{_n(CARD_SAT)}':v='128+(val-128)*{_n(CARD_SAT)}':{on}[hyendd]"
            f';[{i}:v]format=rgba,setpts=PTS-STARTPTS+{dur:.3f}/TB,fade=t=in:st={dur:.3f}:d=0.15:alpha=1[hycard]'
            f';[hyendd][hycard]overlay=0:0:{on}:eof_action=pass[base]')
