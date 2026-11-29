"""Animated facecam frames: setting keys, validation, and the 9 looks drawn as one transparent loop cycle (cached on disk).

Sizes are mockup px on the 288-px-wide phone times k = output_width / 288. Every look is drawn with numpy: the still parts are
painted once per call, and per frame only the pixels that change are repainted (or a few cached states are reused)."""
import hashlib, json, math, os, queue, subprocess, threading
from collections import namedtuple
from collections.abc import Sequence
from fractions import Fraction
from functools import cached_property, lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import styling

KEYS = ('frame_style', 'frame_c1', 'frame_c2', 'frame_thickness', 'frame_glow', 'frame_radius',
        'frame_speed', 'frame_name', 'frame_name_text', 'frame_name_pos', 'frame_live')
STYLES = ('none', 'neon', 'ring', 'hud', 'sticker', 'glass', 'live', 'glitch', 'gold', 'duo')
DEFAULTS = {'frame_style': 'none', 'frame_c1': '#39F3FF', 'frame_c2': '#9B5CFF', 'frame_thickness': 4.0, 'frame_glow': 18.0,
            'frame_radius': 16.0, 'frame_speed': 1.0, 'frame_name': False, 'frame_name_text': '', 'frame_name_pos': 'bottom',
            'frame_live': False}
NUMBERS = {'frame_thickness': (1, 10, 'Frame thickness'), 'frame_glow': (0, 40, 'Frame glow'),
           'frame_radius': (0, 60, 'Frame corner roundness'), 'frame_speed': (0.3, 2.5, 'Frame speed')}


def _flag(body, key, message):
    value = body.get(key)
    if value in (None, ''):
        return DEFAULTS[key]
    if not isinstance(value, bool):
        raise ValueError(message)
    return value


def settings(body):
    """Validated frame settings (all keys, defaults filled) or None when no frame is chosen. Raises ValueError."""
    style = body.get('frame_style')
    if style in (None, '', 'none'):
        return None
    if style not in STYLES:
        raise ValueError('Choose a facecam frame style.')
    out = {'frame_style': style}
    for key in ('frame_c1', 'frame_c2'):
        out[key] = styling.hexcolor(body.get(key), DEFAULTS[key]).upper()
    for key, (lo, hi, name) in NUMBERS.items():
        out[key] = styling.number(body.get(key), DEFAULTS[key], lo, hi, name)
    out['frame_name'] = _flag(body, 'frame_name', 'Name tag must be on or off.')
    out['frame_name_text'] = styling.text_field(body.get('frame_name_text'), 30, 'Name tag text')
    pos = body.get('frame_name_pos')
    pos = DEFAULTS['frame_name_pos'] if pos in (None, '') else pos
    if pos not in ('bottom', 'corner'):
        raise ValueError('Name tag position must be bottom or corner.')
    out['frame_name_pos'] = pos
    out['frame_live'] = _flag(body, 'frame_live', 'Live badge must be on or off.')
    return out


def card(fs, layout):
    """Stack/bottom/side with a frame: the cam fills its whole section and the frame is drawn just inside its edges."""
    return fs is not None and layout in ('stack', 'bottom', 'side')


def frame_box(fs, layout, cam, out_w):
    """Where the frame is drawn for this cam layer. On a full-section cam the box is pulled in by the border width,
    so the border meets the section's edges and no black shows around it."""
    if not card(fs, layout):
        return cam
    i = math.ceil(fs['frame_thickness'] * out_w / 288)
    return {**cam, 'x': cam['x'] + i, 'y': cam['y'] + i, 'w': cam['w'] - 2 * i, 'h': cam['h'] - 2 * i}


def layout_frame(body, layout, width):
    """Layout hints for the graph: {'card', 'radius'} or None when no frame applies."""
    fs = settings(body)
    if fs is None or body.get('template') not in (None, '', 'none'):
        return None
    k = width / 288
    radius = 0 if layout == 'circle' or card(fs, layout) else round(6 * k) if fs['frame_style'] == 'hud' else round(fs['frame_radius'] * k)
    return {'card': card(fs, layout), 'radius': radius}


# ---------- drawing: shared helpers
VERSION = 2                     # bump when the drawing changes: old cached clips are then never reused
CACHE_CAP = 500 * 2**20
FrameLayer = namedtuple('FrameLayer', 'path x y still')
CYCLES = {'neon': 1.8, 'ring': 3.0, 'hud': 2.4, 'sticker': 3.0, 'live': 1.2, 'glitch': 2.2, 'gold': 2.6, 'duo': 2.0}
FONT = Path(__file__).resolve().parent / 'fonts' / 'Poppins-ExtraBold.ttf'
EMOJI = Path('C:/Windows/Fonts/seguiemj.ttf')
WHITE, RED = (255, 255, 255), (255, 46, 77)


def _rgb(colour):
    """'#RRGGBB' or an (r, g, b) tuple -> float32 0..1."""
    if isinstance(colour, str):
        colour = [int(colour.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]
    return np.array(colour, np.float32) / 255


def _ease(t):
    """CSS ease-in-out, cubic-bezier(.42, 0, .58, 1)."""
    lo, hi = 0.0, 1.0
    for _ in range(24):
        u = (lo + hi) / 2
        lo, hi = (u, hi) if 3 * u * (1 - u) ** 2 * .42 + 3 * u * u * (1 - u) * .58 + u ** 3 < t else (lo, u)
    u = (lo + hi) / 2
    return 3 * u * u * (1 - u) + u ** 3


def _swing(p):
    """0 -> 1 at p=.5 -> 0, eased (a keyframe at 50%)."""
    return _ease(2 * p) if p < .5 else _ease(2 - 2 * p)


def _ramp(t, stops):
    """CSS linear-gradient colours (n, 3) at positions t; stop positions are clamped to be non-decreasing, like CSS."""
    pos = np.maximum.accumulate([float(p) for p, _ in stops]) + np.arange(len(stops)) * 1e-6
    cols = np.array([_rgb(c) for _, c in stops])
    return np.stack([np.interp(t, pos, cols[:, i]) for i in range(3)], -1).astype(np.float32)


def _over(buf, a, rgb):
    """Paint colour rgb ((3,) or (n, 3)) with coverage a (n,) over the premultiplied (n, 4) buffer."""
    if a is None:
        return
    buf *= (1 - a)[:, None]
    buf[:, :3] += a[:, None] * rgb
    buf[:, 3] += a


def _straight(buf):
    """Premultiplied float (n, 4) -> straight-alpha uint8 RGBA."""
    a = buf[:, 3:]
    out = np.empty(buf.shape, np.uint8)
    out[:, :3] = np.clip(buf[:, :3] / np.maximum(a, 1e-6) * 255 + .5, 0, 255)
    out[:, 3:] = np.clip(a * 255 + .5, 0, 255)
    return out


def _fill(d, grow=0.0):
    """Antialiased coverage of the shape grown by `grow` px, from its signed distance d."""
    return np.clip(grow - d + .5, 0, 1)


def _band(d, a, b):
    return np.minimum(np.clip(d - a + .5, 0, 1), np.clip(b - d + .5, 0, 1))


def _composite(dst, src, x, y):
    """alpha_composite src onto dst at (x, y), clipped to dst."""
    x, y = int(x), int(y)
    l, t, r, b = max(0, -x), max(0, -y), min(src.width, dst.width - x), min(src.height, dst.height - y)
    if r > l and b > t:
        dst.alpha_composite(src, (x + l, y + t), (l, t, r, b))


def _place(dst, sprite, anchor, at, scale=1.0, alpha=1.0):
    """Composite a premultiplied (RGBa) sprite so its point `anchor` lands on dst point `at`, scaled about that point."""
    if alpha < 1:
        sprite = Image.frombytes('RGBa', sprite.size, (np.asarray(sprite) * alpha).astype(np.uint8).tobytes())
    ix, iy = math.floor(at[0] - anchor[0] * scale), math.floor(at[1] - anchor[1] * scale)
    size = (math.ceil(sprite.width * scale) + 2, math.ceil(sprite.height * scale) + 2)
    coeffs = (1 / scale, 0, anchor[0] + (ix - at[0]) / scale, 0, 1 / scale, anchor[1] + (iy - at[1]) / scale)
    _composite(dst, sprite.transform(size, Image.AFFINE, coeffs, Image.BILINEAR).convert('RGBA'), ix, iy)


def _rgba_sprite(buf, w, h):
    return Image.frombytes('RGBa', (w, h), np.clip(buf * 255 + .5, 0, 255).astype(np.uint8).tobytes())


# ---------- tags: name pill, LIVE pill, REC pill
@lru_cache(maxsize=32)
def _font(path, size):
    return ImageFont.truetype(str(path), size)


def _is_emoji(ch):
    o = ord(ch)
    return 0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or 0x2190 <= o <= 0x23FF


def _runs(text, size, emoji=True):
    """(font, text) runs: emoji with Segoe UI Emoji (dropped when it is missing), the rest with Poppins."""
    runs = []
    for ch in text:
        emo = _is_emoji(ch) or (ch in '\u200d\ufe0f\u20e3' and bool(runs) and runs[-1][0])
        if runs and runs[-1][0] == emo:
            runs[-1][1] += ch
        else:
            runs.append([emo, ch])
    use_emoji = emoji and EMOJI.exists()
    return [(_font(EMOJI if emo else FONT, size), s, emo) for emo, s in runs if use_emoji or not emo]


def _pill_image(text, size, k, bg, border, dot, spacing, emoji):
    s = size * k
    runs = _runs(text, s, emoji)
    if not dot and not ''.join(t for _, t, _ in runs).strip():
        return None
    pad_x, pad_y, bw = 10 * k, 6 * k, (k if border else 0)
    dot_w = (dot[1] + dot[2]) * k if dot else 0
    widths = [f.getlength(t) + spacing * k * len(t) for f, t, _ in runs]
    w, h = math.ceil(dot_w + sum(widths) + 2 * (pad_x + bw)), math.ceil(s + 2 * (pad_y + bw))
    X, Y = np.arange(w, dtype=np.float32)[None, :] + .5, np.arange(h, dtype=np.float32)[:, None] + .5
    r = h / 2
    qx, qy = np.abs(X - w / 2) - (w / 2 - r), np.abs(Y - r) - 0 * X
    d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
    buf = np.zeros((w * h, 4), np.float32)
    _over(buf, _fill(d).reshape(-1) * bg[3], _rgb(bg[:3]))
    if border:
        _over(buf, _band(d, -bw, 0).reshape(-1) * .22, _rgb(WHITE))
    x = pad_x + bw
    if dot:
        dd = np.hypot(X - x - dot[1] * k / 2, Y - h / 2) - dot[1] * k / 2
        _over(buf, _fill(dd).reshape(-1) * dot[0][3], _rgb(dot[0][:3]))
        x += dot_w
    img = Image.fromarray(_straight(buf).reshape(h, w, 4))
    draw = ImageDraw.Draw(img)
    for (font, t, emo), width in zip(runs, widths):
        for part in (t if spacing else [t]):           # letter-spacing: one glyph at a time
            draw.text((x, h / 2), part, font=font, fill=WHITE, anchor='lm', embedded_color=emo)
            x += font.getlength(part) + (spacing * k if spacing else 0)
    return img


def _pill(text, size, k, bg, border=False, dot=None, spacing=0.0):
    """Rounded tag image (straight RGBA), or None when nothing can be drawn. Never raises on odd text."""
    for emoji in (True, False):
        try:
            return _pill_image(text, size, k, bg, border, dot, spacing, emoji)
        except Exception:       # noqa: BLE001 - a font that cannot lay out this text: try without emoji, else no tag
            pass
    return None


class _Tags:
    """Name tag and LIVE pill, placed in output px; drawn over every frame."""
    def __init__(self, fs, box, k, name_text, cycle):
        x, y, w, h = box
        self.rects, self.name, self.live = [], None, None
        name = (name_text or '').strip()[:30] if fs['frame_name'] else ''
        img = _pill(name, 11.5, k, (14, 14, 20, .78), border=True) if name else None
        if img is not None:
            if fs['frame_name_pos'] == 'corner':
                at = (round(x + w - 10 * k - img.width), round(y + 10 * k))
            else:
                at = (round(x + w / 2 - img.width / 2), round(y + h + 12 * k - img.height))
            self.name = (img, at)
            self.rects.append((at[0], at[1], at[0] + img.width, at[1] + img.height))
        pill = _pill('LIVE', 11.5, k, RED + (1,), dot=(WHITE + (1,), 6.5, 4)) if fs['frame_live'] else None
        if pill is not None:
            pad = math.ceil(14 * k * 1.6)
            size = (pill.width + 2 * pad, pill.height + 2 * pad)
            body = Image.new('RGBA', size)
            body.paste(pill, (pad, pad))
            glow = Image.merge('RGBA', (*Image.new('RGB', size, RED).split(), body.getchannel('A').filter(ImageFilter.GaussianBlur(7 * k))))
            self.live = (body.convert('RGBa'), glow.convert('RGBa'), (size[0] / 2, size[1] / 2))
            self.live_at = (x + 10 * k + pill.width / 2, y + 10 * k + pill.height / 2)
            self.beats = max(1, round(cycle / (1.2 / fs['frame_speed']))) if cycle else 1

    def any(self):
        return self.name is not None or self.live is not None

    def paste(self, im, p, ox, oy):
        if self.live is not None:       # beats: scale 1 -> 1.1 with a glow at the middle of each beat
            body, glow, centre = self.live
            t = _swing((p * self.beats) % 1)
            at = (self.live_at[0] - ox, self.live_at[1] - oy)
            if t > .01:
                _place(im, glow, centre, at, 1 + .1 * t, t)
            _place(im, body, centre, at, 1 + .1 * t)
        if self.name is not None:
            img, (x, y) = self.name
            _composite(im, img, x - ox, y - oy)


# ---------- geometry: the shape as a signed distance field, the overlay canvas and its crop to the output
def _ibox(box):
    return tuple(int(round(float(box[c]))) for c in ('x', 'y', 'w', 'h'))


class _Geo:
    def __init__(self, fs, box, out_w, out_h, extra=()):
        k = self.k = out_w / 288
        self.th, self.gl = fs['frame_thickness'] * k, fs['frame_glow'] * k
        x, y, w, h = self.box = _ibox(box)
        self.cx, self.cy = x + w / 2, y + h / 2
        self.circle = bool(box.get('circle'))
        r = round(6 * k) if fs['frame_style'] == 'hud' else round(fs['frame_radius'] * k)
        self.r = min(w, h) / 2 if self.circle else min(r, w / 2, h / 2)
        m = math.ceil(k * (2 * fs['frame_thickness'] + 2.5 * fs['frame_glow'] + 24))
        x0, y0, x1, y1 = x - m, y - m, x + w + m, y + h + m
        for a, b, c, d in extra:
            x0, y0, x1, y1 = min(x0, a), min(y0, b), max(x1, c), max(y1, d)
        self.canvas = (x0, y0, x1, y1)
        cx0, cy0 = min(max(0, x0), out_w - 1), min(max(0, y0), out_h - 1)
        self.crop = (cx0, cy0, max(cx0 + 1, min(out_w, x1)), max(cy0 + 1, min(out_h, y1)))
        self.ox, self.oy = cx0, cy0
        self.size = (self.crop[2] - cx0, self.crop[3] - cy0)

    def grid(self, rect=None):
        x0, y0, x1, y1 = rect or self.crop
        return np.arange(x0, x1, dtype=np.float32)[None, :] + .5, np.arange(y0, y1, dtype=np.float32)[:, None] + .5

    def sdf(self, rect=None, dx=0.0, dy=0.0, skew=0.0):
        """Signed distance to the shape edge (negative inside); the shape moved by (dx, dy) and skewed (CSS skewX) about its centre."""
        X, Y = self.grid(rect)
        Y = Y - dy
        X = X - dx - (math.tan(math.radians(skew)) * (Y - self.cy) if skew else 0)
        if self.circle:
            return np.hypot(X - self.cx, Y - self.cy) - self.r
        qx = np.abs(X - self.cx) - (self.box[2] / 2 - self.r)
        qy = np.abs(Y - self.cy) - (self.box[3] / 2 - self.r)
        return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - self.r

    @cached_property
    def d(self):
        return self.sdf()

    @cached_property
    def out(self):
        """Coverage outside the shape: multiplying by it clears the cam area."""
        return np.clip(self.d + .5, 0, 1)

    def glow(self, grow, blur, dx=0.0, dy=0.0):
        """Gaussian glow (sigma = CSS blur / 2) of the shape grown by `grow` (and moved), drawn on the whole canvas,
        blurred at quarter size and scaled up; returned crop-sized."""
        sigma = blur / 2
        if sigma < .25:
            return np.zeros(self.size[::-1], np.float32)
        im = Image.fromarray(np.round(_fill(self.sdf(self.canvas, dx, dy), grow) * 255).astype(np.uint8))
        small = im.resize((max(1, math.ceil(im.width / 4)), max(1, math.ceil(im.height / 4))), Image.BOX)
        small = small.filter(ImageFilter.GaussianBlur(sigma / 4))
        sx, sy = small.width / im.width, small.height / im.height
        x0, y0 = self.canvas[:2]
        c = self.crop
        big = small.resize(self.size, Image.BILINEAR, box=((c[0] - x0) * sx, (c[1] - y0) * sy, (c[2] - x0) * sx, (c[3] - y0) * sy))
        return np.asarray(big, np.float32) / 255

    def empty(self):
        return np.zeros((self.d.size, 4), np.float32)

    def image(self, buf):
        w, h = self.size
        return Image.fromarray(_straight(buf).reshape(h, w, 4))


class _Px:
    """Crop-sized arrays seen through a pixel selection: all pixels, or only the ones that change per frame."""
    def __init__(self, arrays, idx=None):
        self.arrays, self.idx, self.cache = arrays, idx, {}
        first = next(iter(arrays.values()))
        self.n = first.size if idx is None else len(idx)

    def __getitem__(self, name):
        if name not in self.cache:
            flat = self.arrays[name].reshape(-1)
            self.cache[name] = flat if self.idx is None else flat[self.idx]
        return self.cache[name]

    def empty(self):
        return np.zeros((self.n, 4), np.float32)

    def once(self, name, make):
        """Per-selection precomputed value (made on first use)."""
        if name not in self.cache:
            self.cache[name] = make(self)
        return self.cache[name]


def _pm(a, rgb):
    """Premultiplied (n, 4) layer of colour rgb ((3,) or (n, 3)) with coverage a (n,)."""
    return np.concatenate([a[:, None] * rgb, a[:, None]], 1).astype(np.float32)


def _animate(g, arrays, paint, moving):
    """frame(p) -> RGBA image. The whole crop is painted once at p=0; per frame only the `moving` pixels are repainted."""
    w, h = g.size
    base = _straight(paint(0.0, _Px(arrays))).reshape(h, w, 4)
    idx = np.flatnonzero(moving)
    if not len(idx):
        still = Image.fromarray(base)
        return lambda p: still
    sel = _Px(arrays, idx)

    def frame(p):
        out = base.copy()
        out.reshape(-1, 4)[idx] = _straight(paint(p, sel))
        return Image.fromarray(out)
    return frame


def _states(make, state_of):
    """frame(p) for looks with a few distinct states (or poses shared by several frames): each is drawn once."""
    memo = {}

    def frame(p):
        key = state_of(p)
        if key not in memo:
            memo[key] = make(key)
        return memo[key]
    return frame


def _gradient_t(g, deg, grow):
    """Position along a CSS linear-gradient of angle `deg` over the box grown by `grow` px."""
    X, Y = g.grid()
    a = math.radians(deg)
    w, h = g.box[2] + 2 * grow, g.box[3] + 2 * grow
    t = ((X - g.cx) * math.sin(a) - (Y - g.cy) * math.cos(a)) / (abs(w * math.sin(a)) + abs(h * math.cos(a))) + .5
    return t.astype(np.float32)


# ---------- the 9 looks: each returns frame(p) -> RGBA image of the crop, p in [0, 1)
def _neon(g, fs):
    c1, c2 = _rgb(fs['frame_c1']), _rgb(fs['frame_c2'])
    arr = {'band': _band(g.d, 0, g.th), 'line': _band(g.d, -1.5 * g.k, 0) * .85, 'out': g.out,
           'ga': g.glow(g.th, g.gl * .3), 'gb': g.glow(g.th, g.gl), 'gc': g.glow(g.th, g.gl * 1.6)}

    def terms(s):
        """Glow t (0..1): c1 glow a1 = ga + t*(gb - ga) over c2 glow a2 = t*gc, under the band, cleared inside, white line on top.
        That is a quadratic in t, so each frame is q0 + t*q1 + t*t*q2 of precomputed premultiplied layers."""
        ga, gb, gc, band, line = s['ga'], s['gb'], s['gc'], s['band'], s['line']
        diff, m = gb - ga, s['out'] * (1 - line)       # m: what the clear and the white line leave of the layers below
        top = _pm(line, _rgb(WHITE)) + _pm(m * band, c1)
        under = (m * (1 - band))[:, None]
        q0 = top + under * _pm(ga, c1)
        q1 = under * (_pm(diff, c1) + _pm(gc * (1 - ga), c2))
        q2 = under * _pm(-gc * diff, c2)
        return top, q0, q1, q2, top + under * _pm(gb, c1)

    def paint(p, s):
        top, q0, q1, q2, flash = s.once('terms', terms)
        if .04 <= p < .08:              # the quick flicker: off, a flash of full c1 glow, off
            return (flash if .055 <= p < .065 else top).copy()
        t = _swing(p)
        buf = q2 * (t * t)
        buf += q1 * t
        buf += q0
        return buf
    return _animate(g, arr, paint, ((arr['ga'] + arr['gb'] + arr['gc']) > 0) & (arr['out'] > 0))


def _ring(g, fs):
    X, Y = g.grid()
    ang = (np.degrees(np.arctan2(X - g.cx, g.cy - Y)) / 360) % 1      # 0 at the top, clockwise, like conic-gradient
    lut = _ramp(np.linspace(0, 1, 1024), [(0, fs['frame_c1']), (1 / 3, fs['frame_c2']), (2 / 3, '#FFB020'), (1, fs['frame_c1'])])
    arr = {'band': _band(g.d, 0, g.th), 'ang': ang.astype(np.float32) + 0 * g.d, 'out': g.out, 'glow': g.glow(g.th, g.gl * .6)}

    def paint(p, s):
        buf = s.empty()
        _over(buf, s['glow'], _rgb(fs['frame_c1']))
        _over(buf, s['band'], lut[((s['ang'] - p) % 1 * 1023).astype(np.intp)])
        buf *= s['out'][:, None]
        return buf
    return _animate(g, arr, paint, arr['band'] > 0)


def _gold(g, fs):
    arr = {'band': _band(g.d, 0, g.th), 't': _gradient_t(g, 110, g.th) + 0 * g.d, 'out': g.out, 'glow': g.glow(g.th, g.gl * .5) * .7}

    def paint(p, s):
        sh = 1.1 if p >= .6 else -.2 + 1.3 * _ease(p / .6)          # the light sweep, then held
        cols = _ramp(s['t'], [(0, '#8A6A1F'), (.2, '#F5D77A'), (.4, '#B8902C'), (sh, '#FFF3C4'), (sh + .12, '#B8902C'),
                              (.8, '#F5D77A'), (1, '#8A6A1F')])
        buf = s.empty()
        _over(buf, s['glow'], _rgb((245, 215, 122)))
        _over(buf, s['band'], cols)
        buf *= s['out'][:, None]
        return buf
    sweep, held = _animate(g, arr, paint, arr['band'] > 0), []

    def frame(p):               # the sweep is drawn per frame (not kept: a slow 4K cycle would hold ~1 GB); the held end once
        if p < .6:
            return sweep(p)
        if not held:
            held.append(sweep(.6))
        return held[0]
    return frame


def _duo(g, fs):
    X, _ = g.grid()
    left = (np.clip(g.cx - X + .5, 0, 1) + 0 * g.d).reshape(-1, 1)
    c1, c2 = _rgb(fs['frame_c1']), _rgb(fs['frame_c2'])
    glow, band = g.glow(g.th, g.gl * .5).reshape(-1), _band(g.d, 0, g.th).reshape(-1)

    def make(swapped):
        a, b = (c2, c1) if swapped else (c1, c2)
        buf = g.empty()
        _over(buf, glow, c2)
        _over(buf, band, a * left + b * (1 - left))
        buf *= g.out.reshape(-1, 1)
        return g.image(buf)
    return _states(make, lambda p: p >= .5)


def _live(g, fs):
    buf = g.empty()
    _over(buf, (g.glow(0, g.gl) * .6).reshape(-1), _rgb(RED))
    _over(buf, _band(g.d, 0, g.th).reshape(-1), _rgb(RED))
    buf *= g.out.reshape(-1, 1)
    still = g.image(buf)
    return lambda p: still


def _glass(g, fs):
    k = g.k
    buf = g.empty()
    _over(buf, (g.glow(0, 34 * k, dy=14 * k) * .6).reshape(-1), _rgb((0, 0, 0)))
    _over(buf, (_band(g.d, 0, 1.5 * k) * .55).reshape(-1), _rgb(WHITE))
    buf *= g.out.reshape(-1, 1)
    shine = np.clip(1 - _gradient_t(g, 140, 0) / .38, 0, 1) * .22 * (1 - g.out)
    _over(buf, shine.reshape(-1), _rgb(WHITE))
    still = g.image(buf)
    return lambda p: still


def _glitch(g, fs):
    k, th = g.k, g.th

    def make(state):
        buf = g.empty()
        if state in (0, 3):             # plain white band (state 3: moved down 1)
            _over(buf, _band(g.sdf(dy=k if state == 3 else 0), 0, th).reshape(-1), _rgb(WHITE))
        else:                           # RGB split: pink over cyan, the whole layer moved (and skewed)
            move, split, skew = (3 * k, -5 * k, -2) if state == 1 else (-3 * k, 4 * k, 0)
            outside = np.clip(g.sdf(dx=move, skew=skew) + .5, 0, 1).reshape(-1)
            _over(buf, _fill(g.sdf(dx=move - split, skew=skew), th).reshape(-1) * outside, _rgb('#2EF3FF'))
            _over(buf, _fill(g.sdf(dx=move + split, skew=skew), th).reshape(-1) * outside, _rgb('#FF2E6E'))
        buf *= g.out.reshape(-1, 1)
        return g.image(buf)
    return _states(make, lambda p: 1 if .88 <= p < .91 else 2 if .91 <= p < .94 else 3 if p >= .94 else 0)


def _sticker(g, fs):
    """White band, colour band and hard shadow, rotated -2.5 -> +1.5 deg (and up 3) about the box centre. The cam does not
    rotate, so the cam area is not cleared (that would cut the tilted band); the layer clears its own inside instead."""
    k, t = g.k, fs['frame_thickness']
    x, y, w, h = g.box
    reach = k * (2 * t + 3 + 12)                                        # bands + hard shadow offset
    slack = math.ceil((math.hypot(w, h) / 2 + reach) * .0437 + 3 * k) + 2   # how far 2.5 deg and 3 px can move any of it
    e = math.ceil(reach) + slack
    rect = (x - e, y - e, x + w + e, y + h + e)
    d = g.sdf(rect)
    buf = np.zeros((d.size, 4), np.float32)
    _over(buf, (_fill(g.sdf(rect, 8 * k, 10 * k), (2 * t + 3) * k) * np.clip(d + .5, 0, 1) * .5).reshape(-1), _rgb((0, 0, 0)))
    _over(buf, _band(d, (t + 2) * k, (2 * t + 3) * k).reshape(-1), _rgb(fs['frame_c1']))
    _over(buf, _band(d, 0, (t + 2) * k).reshape(-1), _rgb(WHITE))
    layer = _rgba_sprite(buf, rect[2] - rect[0], rect[3] - rect[1])
    # only the 4 strips round the edge can get any of the tilted layer: the middle of the box stays empty
    hx0, hy0, hx1, hy1 = x + slack, y + slack, max(x + slack, x + w - slack), max(y + slack, y + h - slack)
    strips = []
    for sx0, sy0, sx1, sy1 in ((rect[0], rect[1], rect[2], hy0), (rect[0], hy1, rect[2], rect[3]),
                               (rect[0], hy0, hx0, hy1), (hx1, hy0, rect[2], hy1)):
        sx0, sy0, sx1, sy1 = max(sx0, g.crop[0]), max(sy0, g.crop[1]), min(sx1, g.crop[2]), min(sy1, g.crop[3])
        if sx1 > sx0 and sy1 > sy0:
            strips.append((sx0, sy0, sx1, sy1))

    def make(s):
        a = math.radians(-2.5 + 4 * s)                 # CSS rotate(): clockwise on screen
        cos, sin, ty = math.cos(a), math.sin(a), -3 * k * s
        im = Image.new('RGBA', g.size)
        for sx0, sy0, sx1, sy1 in strips:               # output px -> layer px: undo the move, then the rotation
            ux, uy = sx0 - g.cx, sy0 - g.cy - ty
            coeffs = (cos, sin, g.cx - rect[0] + cos * ux + sin * uy, -sin, cos, g.cy - rect[1] - sin * ux + cos * uy)
            part = layer.transform((sx1 - sx0, sy1 - sy0), Image.AFFINE, coeffs, Image.BILINEAR)
            im.paste(part.convert('RGBA'), (sx0 - g.ox, sy0 - g.oy))
        return im
    return lambda p: make(round(_swing(p), 6))         # eased there and back: -2.5 deg at p=0, +1.5 deg at p=.5


def _bracket(colour, k, th, blur):
    """Top-left HUD bracket (arm 26, stroke th) with its glow as an RGBa sprite, and the pad before its outer corner."""
    arm, sigma = 26 * k, blur / 2
    pad = math.ceil(3 * sigma + 2)
    size = math.ceil(pad * 2 + arm)
    c = np.arange(size, dtype=np.float32)
    long_ = np.clip(np.minimum(c + 1, pad + arm) - np.maximum(c, pad), 0, 1)       # pixel coverage of each arm along an axis
    short = np.clip(np.minimum(c + 1, pad + th) - np.maximum(c, pad), 0, 1)
    cov = long_[None, :] * short[:, None] + short[None, :] * long_[:, None] - short[None, :] * short[:, None]
    buf = np.zeros((size * size, 4), np.float32)
    if sigma >= .25:
        glow = Image.fromarray(np.round(cov * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma))
        _over(buf, np.asarray(glow, np.float32).reshape(-1) / 255, _rgb(colour))
    _over(buf, cov.reshape(-1), _rgb(colour))
    return _rgba_sprite(buf, size, size), pad


def _hud(g, fs):
    k = g.k
    x, y, w, h = g.box
    _, Y = g.grid()
    rows = np.mean([((y + h - (Y - .5 + (i + .5) / 4)) / k) % 3 < 1 for i in range(4)], axis=0)  # 1 px line every 3, from the bottom
    buf = g.empty()
    _over(buf, (rows * .18 * (1 - g.out)).reshape(-1), _rgb((0, 0, 0)))
    base = g.image(buf)
    sprite, pad = _bracket(fs['frame_c1'], k, g.th, g.gl * .4)
    far = sprite.width - pad
    corners = [(x - 6 * k, y - 6 * k, None, (pad, pad)), (x + w + 6 * k, y - 6 * k, Image.FLIP_LEFT_RIGHT, (far, pad)),
               (x - 6 * k, y + h + 6 * k, Image.FLIP_TOP_BOTTOM, (pad, far)), (x + w + 6 * k, y + h + 6 * k, Image.ROTATE_180, (far, far))]
    sprites = [sprite if f is None else sprite.transpose(f) for _, _, f, _ in corners]
    rec = [None if fs['frame_live'] else _pill('REC', 10, k, (0, 0, 0, .6), dot=(RED + (a,), 7, 5), spacing=.5) for a in (1, 0)]  # LIVE takes that spot

    def frame(p):
        im = base.copy()
        t = _swing(p)
        for (cx, cy, _, anchor), spr in zip(corners, sprites):     # each bracket scales about its own corner and fades
            _place(im, spr, anchor, (cx - g.ox, cy - g.oy), 1 + .15 * t, 1 - .35 * t)
        tag = rec[0] if (p * 3) % 1 < .5 else rec[1]                # the REC dot blinks 3 times per cycle
        if tag is not None:
            _composite(im, tag, round(x + 12 * k - g.ox), round(y + 12 * k - g.oy))
        return im
    return frame


LOOKS = {'neon': _neon, 'ring': _ring, 'hud': _hud, 'sticker': _sticker, 'glass': _glass, 'live': _live, 'glitch': _glitch,
         'gold': _gold, 'duo': _duo}


# ---------- public API
def cycle_seconds(fs):
    """Seconds of one loop, or None for a still look (glass; live without the LIVE pill)."""
    style = fs['frame_style']
    base = CYCLES.get(style) if style != 'live' or fs['frame_live'] else None
    if base is None and fs['frame_live']:
        base = 1.2
    return None if base is None else base / fs['frame_speed']


class Frames(Sequence):
    """The cycle's RGBA frames, drawn when read (a 3 s cycle at 1080 wide would hold ~300 MB as a list)."""
    def __init__(self, n, frame):
        self.n, self.frame = n, frame

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(self.n))]
        i = i + self.n if i < 0 else i
        if not 0 <= i < self.n:
            raise IndexError(i)
        return self.frame(i / self.n)


def _layout(fs, box, out_w, out_h, name_text):
    tags = _Tags(fs, _ibox(box), out_w / 288, name_text, cycle_seconds(fs))
    return tags, _Geo(fs, box, out_w, out_h, tags.rects)


def draw(fs, box, out_w, out_h, fps, name_text=''):
    """(frames, ox, oy): one loop cycle of RGBA frames (one for a still look) and the overlay's top-left in output px."""
    cycle = cycle_seconds(fs)
    n = 1 if cycle is None else max(2, round(cycle * fps))
    tags, g = _layout(fs, box, out_w, out_h, name_text)
    look = LOOKS[fs['frame_style']](g, fs)

    def frame(p):
        im = look(p)
        if tags.any():
            im = im.copy()
            tags.paste(im, p, g.ox, g.oy)
        return im
    return Frames(n, frame), g.ox, g.oy


def _key(fs, box, out_w, out_h, fps, name_text):
    x, y, w, h = _ibox(box)
    keep = {k: fs[k] for k in sorted(fs) if k != 'frame_name_text'}      # the drawn name is name_text ('' when the tag is off)
    blob = json.dumps([VERSION, fs['frame_style'], keep, name_text, [x, y, w, h, bool(box.get('circle'))],
                       [out_w, out_h], round(float(fps), 4)], sort_keys=True)
    return hashlib.sha1(blob.encode('utf-8')).hexdigest()


def render(fs, box, out_w, out_h, fps, data, name_text=''):
    """FrameLayer(path, x, y, still): the cached loop clip (.mov, qtrle with alpha) or still (.png), drawn on a cache miss."""
    name_text = (name_text or '').strip() if fs['frame_name'] else ''
    still = cycle_seconds(fs) is None
    folder = Path(data) / 'frame_cache'
    path = folder / (_key(fs, box, out_w, out_h, fps, name_text) + ('.png' if still else '.mov'))
    if path.is_file():
        _, g = _layout(fs, box, out_w, out_h, name_text)
        try:
            os.utime(path)
        except OSError:
            pass
        return FrameLayer(str(path), g.ox, g.oy, still)
    frames, ox, oy = draw(fs, box, out_w, out_h, fps, name_text)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.stem}.{os.getpid()}.{threading.get_ident()}.part')
    try:
        if still:
            frames[0].save(tmp, 'PNG')
        else:
            _encode(frames, fps, tmp)
        try:
            os.replace(tmp, path)
        except OSError:         # Windows: another export wrote this clip first and its ffmpeg has it open; use that one
            if not path.is_file():
                raise
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    prune(folder, keep=path)
    return FrameLayer(str(path), ox, oy, still)


def _encode(frames, fps, path):
    """Pipe the raw RGBA frames to FFmpeg: qtrle .mov with alpha (argb)."""
    try:
        import compat
        compat.ensure_ffmpeg()
    except Exception:       # noqa: BLE001 - ffmpeg may already be on PATH
        pass
    w, h = frames[0].size
    rate = Fraction(float(fps)).limit_denominator(1001)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{w}x{h}', '-r', str(rate), '-i', '-',
           '-c:v', 'qtrle', '-pix_fmt', 'argb', '-f', 'mov', str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    todo = queue.Queue(maxsize=3)

    def pump():                 # writes in its own thread, so the next frame is drawn while FFmpeg encodes this one
        ok = True
        while (chunk := todo.get()) is not None:
            if ok:
                try:
                    proc.stdin.write(chunk)
                except OSError:     # ffmpeg stopped early: its message is read below
                    ok = False
        try:
            proc.stdin.close()
        except OSError:
            pass
    writer = threading.Thread(target=pump, daemon=True)
    writer.start()
    try:
        for im in frames:
            todo.put(im.tobytes())
    except BaseException:
        proc.kill()
        raise
    finally:
        todo.put(None)
        writer.join()
        with proc.stderr:
            err = proc.stderr.read().decode('utf-8', 'replace')
    if proc.wait() != 0:
        raise RuntimeError('Could not write the facecam frame clip: ' + (err.strip()[-300:] or 'ffmpeg failed'))


def prune(folder, cap=None, keep=None):
    """Keep the cache folder under `cap` bytes (default CACHE_CAP): the oldest clips (by mtime) go first; `keep` (the clip
    just written, about to be used) never goes."""
    cap = CACHE_CAP if cap is None else cap
    keep = Path(keep).resolve() if keep else None
    try:
        files = []
        for p in Path(folder).iterdir():
            if p.suffix in ('.mov', '.png') and (keep is None or p.resolve() != keep):
                st = p.stat()
                files.append((st.st_mtime, st.st_size, p))
    except OSError:
        return
    total = sum(size for _, size, _ in files)
    for _, size, p in sorted(files):
        if total <= cap:
            break
        try:
            p.unlink()
            total -= size
        except OSError:
            pass


def name_for(body, data):
    """Name tag text: the clip's own text, else its creator's display name, else the uploader, else ''."""
    text = str(body.get('frame_name_text') or '').strip()
    if text:
        return text
    try:
        import creators
        c = creators.creator_of(creators.read_store(data), body)
        if c and (c.get('display_name') or c.get('name')):
            return str(c.get('display_name') or c.get('name'))
    except Exception:       # noqa: BLE001 - a broken creator store must not stop an export
        pass
    return str(body.get('uploader') or '')
