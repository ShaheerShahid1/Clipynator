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
