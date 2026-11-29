"""Opening-heading looks beyond the four ASS ones: setting keys, validation, layout and drawing of the final still.

Sizes are mockup px on the 288 x 512 phone times k = min(W / 288, H / 512). Each word is drawn once as its own sprite
(fill, stroke, shadow) over one static background (bars, card, strip, bubble), so an entrance can move the words."""
import hashlib, json, math, os, threading
from collections import namedtuple
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter
import frames, layouts, styling

KEYS = ('hook_in', 'hook_pos', 'hook_key', 'hook_c1', 'hook_c2', 'hook_size')
OLD_LOOKS = ('impact', 'neon', 'banner', 'box')
NEW_LOOKS = ('impact2', 'highlight', 'glass', 'outline', 'split', 'news', 'gradient', 'bubble')
ENTRANCES = ('pop', 'slide', 'drop', 'punch', 'wipe', 'type')
POSITIONS = ('under_cam', 'middle', 'over_cam')
DEFAULTS = {'hook_in': 'pop', 'hook_pos': 'under_cam', 'hook_key': '', 'hook_c1': '#FFE600', 'hook_c2': '#FF3D6E', 'hook_size': 1.0}
# A new look whose text cannot be drawn (e.g. Hindi) is written as the closest old ASS look.
FALLBACK = {'impact2': 'impact', 'outline': 'impact', 'gradient': 'impact', 'highlight': 'banner', 'split': 'banner',
            'glass': 'box', 'bubble': 'box', 'news': 'box'}


def _choice(body, key, allowed, message):
    value = body.get(key)
    value = DEFAULTS[key] if value in (None, '') else value
    if value not in allowed:
        raise ValueError(message)
    return value


def settings(body):
    """Validated heading settings (all 6 keys plus hook_style, defaults filled) for a new look, else None.
    The keys are validated whenever present, even with an old look. Raises ValueError."""
    entrance = _choice(body, 'hook_in', ENTRANCES, 'Choose a heading entrance: pop, slide, drop, punch, wipe or type.')
    position = _choice(body, 'hook_pos', POSITIONS, 'Choose where the heading goes: under the facecam, middle or over the facecam.')
    c1 = styling.hexcolor(body.get('hook_c1'), DEFAULTS['hook_c1']).upper()
    c2 = styling.hexcolor(body.get('hook_c2'), DEFAULTS['hook_c2']).upper()
    size = styling.number(body.get('hook_size'), DEFAULTS['hook_size'], .7, 1.4, 'Heading size')
    key = styling.text_field(body.get('hook_key'), 30, 'key word')
    look = body.get('hook_style')
    if look not in NEW_LOOKS:
        return None
    return {'hook_style': look, 'hook_in': entrance, 'hook_pos': position, 'hook_key': key, 'hook_c1': c1, 'hook_c2': c2,
            'hook_size': size}


# ---------- text rules (ported 1:1 to the Editor's JavaScript)
def drawable(text):
    """True when Pillow can draw every character (Poppins Black or the emoji font): Latin text and emoji."""
    def ok(ch):
        o = ord(ch)
        return (o < 0x80 or 0xA0 <= o <= 0x24F or 0x2000 <= o <= 0x206F or 0x20A0 <= o <= 0x20CF or o in (0x200D, 0xFE0F)
                or frames._is_emoji(ch))
    return all(ok(ch) for ch in str(text))


def clean(text):
    """Whitespace collapsed and cut to 60 characters at a word boundary, exactly as `captions.hook_lines`."""
    text = ' '.join(str(text or '').split())
    if len(text) > 60:
        text = text[:60].rsplit(' ', 1)[0]
    return text


def _core(word):
    return ''.join(ch for ch in word.lower() if ch.isalnum())


def accent_index(words, key):
    """Indexes of the words drawn in the accent colour: every word matching the key word (letters and digits, any
    case); with no key word, the one `hooks.keyword` picks."""
    if key:
        core = _core(key)
        return {i for i, word in enumerate(words) if core and _core(word) == core}
    import hooks
    best = hooks.keyword([' '.join(words)])
    return {best[1]} if best else set()


# ---------- position
def cam_layer(layout, top, W, H):
    return next((layer for layer in layouts.geometry(layout, top, W, H)['layers'] if layer['source'] == 'cam'), None)


def top_y(pos, layout, cam, W, H, box_h, hook_y):
    """Top of the heading box: under the facecam (above it when there is no room below), over it, or in the middle."""
    k = min(W / 288, H / 512); safe = round(72 * H / 1920)
    if pos == 'middle': y = round(H * 300 / 512)
    elif cam is None or layout == 'side': y = hook_y
    elif pos == 'over_cam': y = max(cam['y'] + round(6 * k), safe)
    else:
        y = cam['y'] + cam['h'] + round(12 * k)
        if y + box_h > H - round(H * .06): y = max(safe, cam['y'] - box_h - round(12 * k))
    return max(0, min(y, H - box_h))


# ---------- drawing
FONT = Path(__file__).resolve().parent / 'fonts' / 'Poppins-Black.ttf'
Sprite = namedtuple('Sprite', 'image x y index')
Layers = namedtuple('Layers', 'background sprites box lines k F')
_Block = namedtuple('_Block', 'size ls words runs widths space lines width')
WHITE, BLACK, INK = (255, 255, 255), (0, 0, 0), (17, 17, 17)
UPPER = ('impact2', 'highlight', 'outline', 'gradient')
FONT_PX = {'glass': 21, 'bubble': 20, 'news': 18}                 # the rest 24 (split: 17 kicker, 26 label)
# how much narrower than the frame the look's text is (mockup px): 14 each side, plus the look's own padding
INSET = {'impact2': 28, 'outline': 28, 'gradient': 28, 'split': 28, 'highlight': 40, 'glass': 52, 'bubble': 56, 'news': 30}


def _rgb(colour):
    return tuple(int(colour.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))


@lru_cache(maxsize=4)
def _cmap(path):
    """Code points the font file has glyphs for."""
    from fontTools.ttLib import TTFont
    with open(path, 'rb') as f, TTFont(f, lazy=True) as tt:
        return frozenset(tt['cmap'].getBestCmap())


def _emoji_cmap():
    try:
        return _cmap(str(frames.EMOJI)) if frames.EMOJI.exists() else frozenset()
    except Exception:           # noqa: BLE001 - an unreadable emoji font: emoji are left out
        return frozenset()


def _runs(word, size):
    """(font, text, is_emoji, advance) runs of one word: emoji with the emoji font, the rest with Poppins Black.
    A character neither font has is left out (never a missing-glyph box). U+FE0F / U+200D are left out too: Pillow's basic
    layout cannot use them (FE0F would draw a 1.4 em blank); a non-ASCII character followed by FE0F (©️ ‼️) is an emoji."""
    text_cmap, emoji_cmap = _cmap(str(FONT)), _emoji_cmap()
    parts = []
    for n, ch in enumerate(word):
        o = ord(ch)
        if o in (0x200D, 0xFE0F):
            continue
        styled = o >= 0x80 and word[n + 1:n + 2] == chr(0xFE0F)
        emo = (frames._is_emoji(ch) or styled or o not in text_cmap) and o in emoji_cmap
        if not emo and o not in text_cmap:
            continue
        if parts and parts[-1][0] == emo:
            parts[-1][1] += ch
        else:
            parts.append([emo, ch])
    runs = []
    for emo, text in parts:
        font = frames._font(frames.EMOJI if emo else FONT, size)
        try:
            runs.append((font, text, emo, font.getlength(text)))
        except Exception:       # noqa: BLE001 - a run the font cannot lay out is left out, never a crash
            pass
    return runs


def _block(words, size, ls, width):
    """Greedy word wrap of `words` at font `size` px and letter-spacing `ls` px into lines no wider than `width`."""
    runs = [_runs(word, size) for word in words]
    widths = [sum(adv + ls * len(text) for _, text, _, adv in rs) for rs in runs]
    space = frames._font(FONT, size).getlength(' ') + ls
    lines, line, used = [], [], 0.0
    for i, w in enumerate(widths):
        if line and used + space + w > width:
            lines.append(line)
            line = []
        used = used + space + w if line else w
        line.append(i)
    if line:
        lines.append(line)
    return _Block(size, ls, words, runs, widths, space, lines, width)


def _line_w(b, line):
    return sum(b.widths[i] for i in line) + b.space * (len(line) - 1)


def _fit(make):
    """(shrink factor, blocks): x0.92 while there are more than 3 lines (down to 0.6), then until every word fits."""
    s = 1.0
    blocks = make(s)
    while sum(len(b.lines) for b in blocks) > 3 and s > .6:
        s *= .92
        blocks = make(s)
    for _ in range(12):
        over = max(max(b.widths, default=0) / b.width for b in blocks)
        if over <= 1:
            break
        s /= over * 1.005
        blocks = make(s)
    return s, blocks


def _placed(b, y0, left):
    """(line number, word index, pen x, baseline) of every word; left(line_width) is the line's left edge."""
    asc, desc = frames._font(FONT, b.size).getmetrics()
    lh = 1.08 * b.size
    for n, line in enumerate(b.lines):
        x, base = left(_line_w(b, line)), y0 + n * lh + (lh - asc - desc) / 2 + asc
        for i in line:
            yield n, i, x, base
            x += b.widths[i] + b.space


def _mask(size, runs, at, ls, grow=0.0):
    """Coverage (L) of the non-emoji glyphs drawn from pen point `at` on the baseline, grown by `grow` px."""
    m = Image.new('L', size)
    d, (x, y) = ImageDraw.Draw(m), at
    for font, text, emo, adv in runs:
        if emo:
            x += adv + ls * len(text)
            continue
        for part in (text if ls else [text]):        # letter-spacing: one glyph at a time
            d.text((x, y), part, font=font, fill=255, anchor='ls', stroke_width=grow, stroke_fill=255)
            x += font.getlength(part) + ls
    return m


def _emoji(img, runs, at, ls):
    d, (x, y) = ImageDraw.Draw(img), at
    for font, text, emo, adv in runs:
        if emo:
            try:
                d.text((x, y), text, font=font, anchor='ls', embedded_color=True)
            except Exception:   # noqa: BLE001 - an emoji the font cannot draw is skipped
                pass
        x += adv + ls * len(text)


def _paint(img, mask, rgb, alpha=1.0, at=(0, 0)):
    """Composite colour `rgb` through coverage `mask` onto img with the mask's top-left at `at` (clipped)."""
    layer = Image.new('RGBA', mask.size, tuple(rgb) + (0,))
    layer.putalpha(mask if alpha >= 1 else mask.point(lambda v: round(v * alpha)))
    frames._composite(img, layer, round(at[0]), round(at[1]))


def _gradient_fill(img, mask, left, k, W, c1, c2):
    """Fill the mask with the block gradient c1 -> c2 running from frame x 14k to W - 14k (left = the image's frame x)."""
    t = np.clip((left + np.arange(img.width) + .5 - 14 * k) / max(1.0, W - 28 * k), 0, 1)[:, None]
    row = np.array(c1, np.float32) * (1 - t) + np.array(c2, np.float32) * t
    rgb = np.broadcast_to((row + .5).astype(np.uint8), (img.height, img.width, 3))
    layer = Image.fromarray(np.ascontiguousarray(rgb))
    layer.putalpha(mask)
    img.alpha_composite(layer)


def _disk(mask, r, grow):
    """Grey dilation (grow) or erosion of an L mask by a round disk of radius r px."""
    a, R = np.asarray(mask), math.floor(r)
    h, w = a.shape
    p = np.pad(a, R)
    out = None
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            if dx * dx + dy * dy <= r * r + 1e-6:
                v = p[R + dy:R + dy + h, R + dx:R + dx + w]
                out = v.copy() if out is None else (np.maximum if grow else np.minimum)(out, v, out=out)
    return Image.fromarray(out)


def _word(look, b, i, x, base, k, colour, W=0, c=None, accent=False):
    """Word i of block b drawn with its fill, stroke and shadow at pen x / baseline: (RGBA image, left, top, core).
    core = the frame rect that places the word (its soft edge left out), or None for the whole image."""
    runs, ls = b.runs[i], b.ls
    asc, desc = frames._font(FONT, b.size).getmetrics()
    pad = math.ceil(12 * k) + 4
    left, top = math.floor(x) - pad, math.floor(base - asc) - pad
    size = (math.ceil(b.widths[i]) + 2 * pad, asc + desc + 2 * pad)
    at = (x - left, base - top)
    img = Image.new('RGBA', size, (0, 0, 0, 0))

    def glyph(dx=0.0, dy=0.0, grow=0.0):
        return _mask(size, runs, (at[0] + dx, at[1] + dy), ls, grow)
    if look == 'impact2':                       # black stroke 3.5 and its black shadow 5 below
        _paint(img, glyph(0, 5 * k, 3.5 * k), BLACK)
        _paint(img, glyph(grow=3.5 * k), BLACK)
        _paint(img, glyph(), colour)
    elif look == 'kicker':                      # split line 1: black stroke 2.5
        _paint(img, glyph(grow=2.5 * k), BLACK)
        _paint(img, glyph(), colour)
    elif look == 'outline':                     # hollow ring (glyph grown minus shrunk by a disk), c2 shadow of the grown glyph
        m, r = glyph(), max(1.0, 1.25 * k)
        grown = _disk(m, r, True)
        _paint(img, grown, c['c2'], at=(4 * k, 4 * k))
        _paint(img, m if accent else ImageChops.subtract(grown, _disk(m, r, False)), colour)
    elif look == 'gradient':                    # black shadow 3 below and gradient fill, over a soft black edge
        m, shadow = glyph(), glyph(0, 3 * k)
        _paint(img, shadow, BLACK)
        _gradient_fill(img, m, left, k, W, c['c1'], c['c2'])
        _emoji(img, runs, at, ls)
        bbox = img.getbbox()
        core = bbox and (left + bbox[0], top + bbox[1], left + bbox[2], top + bbox[3])
        edge = _disk(ImageChops.lighter(m, shadow), max(1.0, k), True).filter(ImageFilter.GaussianBlur(2 * k))
        out = Image.new('RGBA', size, (0, 0, 0, 0))
        _paint(out, edge, BLACK)
        out.alpha_composite(img)
        return out, left, top, core
    else:                                       # plain fill
        _paint(img, glyph(), colour)
    _emoji(img, runs, at, ls)
    return img, left, top, None


def _sdf(box, r, margin=1, grid=None):
    """Signed distance (px) to the rounded rectangle box = (x0, y0, x1, y1) over its pixel bounds grown by `margin`
    (or over grid = (left, top, w, h)): (array, left, top)."""
    x0, y0, x1, y1 = box
    left, top = math.floor(x0) - margin, math.floor(y0) - margin
    w, h = math.ceil(x1) + margin - left, math.ceil(y1) + margin - top
    if grid:
        left, top, w, h = grid
    X = np.arange(w, dtype=np.float32)[None, :] + left + .5
    Y = np.arange(h, dtype=np.float32)[:, None] + top + .5
    hw, hh = (x1 - x0) / 2, (y1 - y0) / 2
    r = max(0.0, min(r, hw, hh))
    qx, qy = np.abs(X - (x0 + x1) / 2) - (hw - r), np.abs(Y - (y0 + y1) / 2) - (hh - r)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r, left, top


def _cover(a):
    return Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8))


def _rect(img, box, r, rgb, alpha=1.0, origin=(0, 0)):
    """Antialiased rounded rectangle; box in frame px, origin = the image's frame top-left."""
    d, left, top = _sdf(box, r)
    _paint(img, _cover(.5 - d), rgb, alpha, (left - origin[0], top - origin[1]))


def _canvas(W, y0, y1):
    """Transparent full-width background for frame rows y0..y1: (image, frame top-left)."""
    return Image.new('RGBA', (W, math.ceil(y1) - math.floor(y0)), (0, 0, 0, 0)), (0, math.floor(y0))


def _rotate(img, deg):
    """Rotated counter-clockwise about its centre (CSS rotate(-deg)), without dark fringes."""
    return img.convert('RGBa').rotate(deg, Image.BICUBIC, expand=True).convert('RGBA')


def _split(words, hs, c, k, W, size):
    """Two-line split: small stroked kicker (first half, upper case) over a big tilted c2 label (one sprite, its shadow
    included). No background."""
    n = len(words)
    first, rest = [w.upper() for w in words[:n // 2]], words[n // 2:]
    s, (b1, b2) = _fit(lambda s: (_block(first, 17 * size * s, k, W - 28 * k), _block(rest, 26 * size * s, 0, W - 48 * k)))
    cx = W / 2
    parts = [_word('kicker', b1, i, x, base, k, WHITE) for _, i, x, base in _placed(b1, 0, lambda lw: cx - lw / 2)]
    accents = accent_index(rest, hs['hook_key'])
    lw = max(_line_w(b2, line) for line in b2.lines) + 20 * k
    lh = len(b2.lines) * 1.08 * b2.size + 8 * k
    top = len(b1.lines) * 1.08 * b1.size + 4 * k if b1.lines else 0
    pad = math.ceil(12 * k)
    cw, ch = math.ceil(lw) + 2 * pad, math.ceil(lh) + 2 * pad
    rect = ((cw - lw) / 2, (ch - lh) / 2, (cw + lw) / 2, (ch + lh) / 2)
    face, shadow = Image.new('RGBA', (cw, ch), (0, 0, 0, 0)), Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
    _rect(shadow, (rect[0], rect[1] + 6 * k, rect[2], rect[3] + 6 * k), 8 * k, BLACK)
    _rect(face, rect, 8 * k, c['c2'])
    for _, i, x, base in _placed(b2, rect[1] + 3 * k, lambda w: cw / 2 - w / 2):
        img, x0, y0, _ = _word('plain', b2, i, x, base, k, c['c1'] if i in accents else WHITE)
        frames._composite(face, img, x0, y0)
    face, shadow = _rotate(face, 2), _rotate(shadow, 2)
    shadow.alpha_composite(face)                # the shadow is part of the label sprite: it enters with the label
    at = (round(cx - face.width / 2), round(top + lh / 2 - face.height / 2))
    lines = [[b.words[i] for i in line] for b in (b1, b2) for line in b.lines]
    return None, parts + [(shadow, *at, None)], lines, s


def _layout(look, words, hs, k, W):
    """The look drawn with frame x (centred on W / 2) and y from 0: (background part or None, word parts, lines, s)."""
    c = {'c1': _rgb(hs['hook_c1']), 'c2': _rgb(hs['hook_c2'])}
    size = hs['hook_size'] * k
    if look == 'split':
        return _split(words, hs, c, k, W, size)
    cx = W / 2
    cased = [w.upper() for w in words] if look in UPPER else list(words)
    ls = 3 * k if look == 'outline' else 0     # outline: room between letters so the rings do not touch
    s, (b,) = _fit(lambda s: (_block(cased, FONT_PX.get(look, 24) * size * s, ls, W - INSET[look] * k),))
    accents = set() if look == 'gradient' else accent_index(cased, hs['hook_key'])
    asc, desc = frames._font(FONT, b.size).getmetrics()
    lh = 1.08 * b.size
    text_h = len(b.lines) * lh
    widest = max(_line_w(b, line) for line in b.lines)
    background, y0, left = None, 0.0, (lambda lw: cx - lw / 2)
    if look == 'highlight':                     # a c1 bar per line over 12 %..88 % of the font's content box
        bg, origin = _canvas(W, 0, text_h + 2)
        for n, line in enumerate(b.lines):
            lw, ct = _line_w(b, line), n * lh + (lh - asc - desc) / 2
            bar = (cx - lw / 2 - 6 * k, ct + .12 * (asc + desc), cx + lw / 2 + 6 * k, ct + .88 * (asc + desc))
            _rect(bg, bar, 0, c['c1'], origin=origin)
        background = (bg, *origin, None)
    elif look == 'glass':                       # translucent card, thin light border, soft shadow outside the card
        card, blur = (cx - widest / 2 - 12 * k, 0, cx + widest / 2 + 12 * k, text_h + 16 * k), 13 * k
        margin = math.ceil(10 * k + 3 * blur)
        bg, origin = _canvas(W, -margin, card[3] + margin)
        d, l, t = _sdf(card, 14 * k, margin)
        inside = np.clip(.5 - d, 0, 1)
        sd = _sdf((card[0], card[1] + 10 * k, card[2], card[3] + 10 * k), 14 * k, grid=(l, t, d.shape[1], d.shape[0]))[0]
        soft = np.asarray(_cover(.5 - sd).filter(ImageFilter.GaussianBlur(blur)), np.float32) / 255
        at = (l - origin[0], t - origin[1])
        _paint(bg, _cover(soft * (1 - inside)), BLACK, .45, at)       # CSS box-shadow is not painted under the box
        _paint(bg, _cover(inside), (18, 18, 26), .72, at)
        _paint(bg, _cover(np.minimum(inside, np.clip(d + max(1.0, k) + .5, 0, 1))), WHITE, .28, at)
        # the card, not its soft shadow, is what lands at the heading position
        background, y0 = (bg, *origin, (math.floor(card[0]), 0, math.ceil(card[2]), math.ceil(card[3]))), 8 * k
    elif look == 'bubble':                      # white bubble with a tail at its bottom left, hard soft-black shadow
        bub = (cx - widest / 2 - 14 * k, 0, cx + widest / 2 + 14 * k, text_h + 18 * k)
        bg, origin = _canvas(W, 0, bub[3] + 16 * k + 2)
        shape = Image.new('L', bg.size)
        d, l, t = _sdf(bub, 18 * k)
        shape.paste(_cover(.5 - d), (l - origin[0], t - origin[1]))
        q = 4                                   # the tail is drawn 4x larger, then reduced (antialiasing)
        tl, tt = math.floor(bub[0] + 34 * k) - 1, math.floor(bub[3]) - 1
        tail = Image.new('L', ((math.ceil(20 * k) + 3) * q, (math.ceil(10 * k) + 3) * q))
        apex = (bub[0] + 44 * k - tl, bub[3] + 10 * k - tt)
        ImageDraw.Draw(tail).polygon([((bub[0] + 34 * k - tl) * q, (bub[3] - .5 - tt) * q), ((bub[0] + 54 * k - tl) * q,
                                     (bub[3] - .5 - tt) * q), (apex[0] * q, apex[1] * q)], fill=255)
        tail = tail.reduce(q)
        box = (tl - origin[0], tt - origin[1], tl - origin[0] + tail.width, tt - origin[1] + tail.height)
        shape.paste(ImageChops.lighter(shape.crop(box), tail), box[:2])
        _paint(bg, shape, BLACK, .35, (0, 6 * k))
        _paint(bg, shape, WHITE)
        background, y0 = (bg, *origin, None), 9 * k
    elif look == 'news':                        # "BREAKING" tag over a full-width white strip with a c2 left border
        tag_font = frames._font(FONT, 11 * k)
        ta, td = tag_font.getmetrics()
        tag_w, tag_h = sum(tag_font.getlength(ch) + k for ch in 'BREAKING') + 16 * k, ta + td + 8 * k
        strip_b = tag_h + text_h + 14 * k
        bg, origin = _canvas(W, 0, strip_b)
        _rect(bg, (12 * k, 0, 12 * k + tag_w, tag_h), 0, c['c2'])
        _rect(bg, (0, tag_h, W, strip_b), 0, WHITE)
        _rect(bg, (0, tag_h, 6 * k, strip_b), 0, c['c2'])
        x, draw = 20 * k, ImageDraw.Draw(bg)
        for ch in 'BREAKING':
            draw.text((x, 4 * k + ta), ch, font=tag_font, fill=WHITE, anchor='ls')
            x += tag_font.getlength(ch) + k
        background, y0, left = (bg, *origin, None), tag_h + 7 * k, (lambda lw: 18 * k)
    plain = {'highlight': BLACK, 'news': INK, 'bubble': INK}.get(look, WHITE)
    accent = c['c2'] if look in ('highlight', 'news', 'bubble') else c['c1']
    parts = [_word(look, b, i, x, base, k, accent if i in accents else plain, W, c, i in accents)
             for _, i, x, base in _placed(b, y0, left)]
    return background, parts, [[b.words[i] for i in line] for line in b.lines], s


def _trim(part):
    """(image cropped to its visible pixels, left, top, core rect), or None when nothing shows. The core rect places the
    heading: the part's own when given (glass card, gradient word without its soft edge), else the visible pixels."""
    img, x, y, core = part
    bbox = img.getbbox()
    if bbox is None:
        return None
    x0, y0 = x + bbox[0], y + bbox[1]
    img = img.crop(bbox)
    return img, x0, y0, core or (x0, y0, x0 + img.width, y0 + img.height)


def layers(hs, text, layout, top, W, H):
    """The heading's final frame in the W x H output: a static background and one sprite per word (split: the label
    is one sprite), all placed. The visible element (not a soft shadow) is centred and lands at `top_y`; `box` is
    everything drawn, clipped to the frame. Raises ValueError for empty text."""
    text = clean(text)
    if not text:
        raise ValueError('Heading text is empty.')
    hs = {**DEFAULTS, **hs}
    look = hs['hook_style']
    k = min(W / 288, H / 512)
    background, parts, lines, s = _layout(look, text.split(), hs, k, W)
    background = _trim(background) if background else None
    parts = [p for p in map(_trim, parts) if p]
    shown = ([background] if background else []) + parts
    if shown:
        cores = [p[3] for p in shown]
        ax0, ay0 = min(r[0] for r in cores), min(r[1] for r in cores)
        ax1, ay1 = max(r[2] for r in cores), max(r[3] for r in cores)
        ux0, uy0 = min(p[1] for p in shown), min(p[2] for p in shown)
        ux1, uy1 = max(p[1] + p[0].width for p in shown), max(p[2] + p[0].height for p in shown)
    else:                                       # nothing drawable (an emoji without the emoji font)
        ax0, ay0, ax1, ay1 = ux0, uy0, ux1, uy1 = W // 2, 0, W // 2 + 1, 1
    hook_y = layouts.text_positions(layout, top, 1450, W, H)['hook_y']
    y = top_y(hs['hook_pos'], layout, cam_layer(layout, top, W, H), W, H, ay1 - ay0, hook_y)
    dx, dy = (0 if look == 'news' else (W - (ax1 - ax0)) // 2) - ax0, y - ay0
    x0, y0, x1, y1 = max(0, ux0 + dx), max(0, uy0 + dy), min(W, ux1 + dx), min(H, uy1 + dy)
    if background:
        background = (background[0], background[1] + dx, background[2] + dy)
    sprites = [Sprite(img, x + dx, y + dy, n) for n, (img, x, y, _) in enumerate(parts)]
    return Layers(background, sprites, (x0, y0, x1 - x0, y1 - y0), lines, k, 24 * hs['hook_size'] * k * s)


def place(hs, text, layout, top, W, H):
    """(x, y, w, h) of the heading in the output frame."""
    return layers(hs, text, layout, top, W, H).box


def compose(lay):
    """The final frame of `lay` cropped to its box."""
    x, y, w, h = lay.box
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    if lay.background:
        frames._composite(img, lay.background[0], lay.background[1] - x, lay.background[2] - y)
    for sp in lay.sprites:
        frames._composite(img, sp.image, sp.x - x, sp.y - y)
    return img


def still(hs, text, layout, top, W, H):
    """(final frame cropped to the heading box, its left, its top)."""
    lay = layers(hs, text, layout, top, W, H)
    return compose(lay), lay.box[0], lay.box[1]


# ---------- entrances (bezier, word_motion, block_motion, entrance_seconds: ported 1:1 to the Editor's JavaScript)
def _clamp(v):
    return min(max(v, 0.0), 1.0)


def bezier(x1, y1, x2, y2, t):
    """CSS cubic-bezier(x1, y1, x2, y2) at time t: the curve point s with x(s) = t (60 bisection steps), then y(s)."""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(60):
        s = (lo + hi) / 2
        u = 1 - s
        if 3 * u * u * s * x1 + 3 * u * s * s * x2 + s * s * s < t:
            lo = s
        else:
            hi = s
    s = (lo + hi) / 2
    u = 1 - s
    return 3 * u * u * s * y1 + 3 * u * s * s * y2 + s * s * s


def word_motion(entrance, t, i):
    """(scale, dx, dy, rot_deg, alpha) of word i at t seconds; dx / dy in mockup px, rot in CSS degrees (clockwise).
    Before its delay (0.07 s a word) a word holds its start state. Block entrances: the identity."""
    if entrance == 'pop':
        e = bezier(.2, 1.6, .4, 1, (t - .07 * i) / .45)
        return (.2 + .8 * e, 0, 0, 0, _clamp(e))
    if entrance == 'drop':
        e = bezier(.3, 1.5, .5, 1, (t - .07 * i) / .55)
        return (1, 0, -60 * (1 - e), -8 * (1 - e), _clamp(e))
    if entrance == 'type':
        return (1, 0, 0, 0, 1 if t >= .11 * (i + 1) else 0)
    return (1, 0, 0, 0, 1)


def block_motion(entrance, t):
    """(scale, dx, dy, alpha, blur, reveal) of the whole heading at t seconds; dx / dy / blur in mockup px, reveal the
    share of the wipe shown. Per-word entrances: the identity."""
    if entrance == 'slide':
        e = bezier(.2, .9, .3, 1, t / .5)
        return (1, 0, 40 * (1 - e), _clamp(e), 0, 1)
    if entrance == 'punch':
        e = bezier(.2, 1.4, .4, 1, t / .4)
        return (2.2 - 1.2 * e, 0, 0, _clamp(e), max(0, 6 * (1 - e)), 1)
    if entrance == 'wipe':
        e = bezier(0, 0, .58, 1, t / .6)
        return (1, 0, 0, 1, 0, e)
    return (1, 0, 0, 1, 0, 1)


def entrance_seconds(entrance, n):
    """How long the entrance of a heading of n sprites takes."""
    if entrance == 'pop':
        return .45 + .07 * (n - 1)
    if entrance == 'drop':
        return .55 + .07 * (n - 1)
    if entrance == 'type':
        return .11 * n
    return {'slide': .5, 'punch': .4, 'wipe': .6}[entrance]


# ---------- the animated layer
VERSION = 1                     # bump when the drawing changes: old cached clips are then never reused
HeadLayer = namedtuple('HeadLayer', 'path x y seconds')
PER_WORD = ('pop', 'drop', 'type')


def _frame_count(entrance, n, fps):
    # the rounding stops .8 * 30 = 24.000000000000004 from adding a frame
    return math.ceil(round(entrance_seconds(entrance, n) * fps, 6)) + 1


def _fade(img, alpha):
    """A premultiplied (RGBa) image with every channel times alpha."""
    if alpha >= 1:
        return img
    lut = [round(v * alpha) for v in range(256)]
    return img.point(lut * 4)


def _transform(dst, src, centre, at, scale, deg=0.0, alpha=1.0):
    """Composite the premultiplied (RGBa) src onto dst (RGBA) scaled by `scale` and turned `deg` CSS degrees (clockwise)
    about its point `centre`, which lands on dst point `at`. Bicubic; clipped to dst."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    hw, hh = src.width / 2, src.height / 2       # half the source rotated and scaled: the drawn area's half size
    ex, ey = (abs(c) * hw + abs(s) * hh) * scale, (abs(s) * hw + abs(c) * hh) * scale
    vx, vy = hw - centre[0], hh - centre[1]       # where the source middle lands, about which the drawn area is centred
    mx, my = at[0] + (c * vx - s * vy) * scale, at[1] + (s * vx + c * vy) * scale
    x0, y0 = max(0, math.floor(mx - ex) - 2), max(0, math.floor(my - ey) - 2)
    x1, y1 = min(dst.width, math.ceil(mx + ex) + 2), min(dst.height, math.ceil(my + ey) + 2)
    if x1 <= x0 or y1 <= y0 or scale <= 0 or alpha <= 0:
        return
    # dst point P -> src point: R(-deg) (P - at) / scale + centre
    a, b, d, e = c / scale, s / scale, -s / scale, c / scale
    px, py = x0 - at[0], y0 - at[1]
    coeffs = (a, b, a * px + b * py + centre[0], d, e, d * px + e * py + centre[1])
    out = _fade(src.transform((x1 - x0, y1 - y0), Image.AFFINE, coeffs, Image.BICUBIC), alpha)
    dst.alpha_composite(out.convert('RGBA'), (x0, y0))


def _identity(m):
    return abs(m[0] - 1) < 1e-9 and m[1] == m[2] == 0 and m[3] == 0 and m[4] >= 1


def _visible(img, left=0, top=0):
    """(img cropped to its drawn pixels (alpha > 0), its left, its top), or None when nothing is drawn."""
    bbox = img.getchannel('A').getbbox()
    if bbox is None:
        return None
    return img.crop(bbox), left + bbox[0], top + bbox[1]


def draw(hs, text, layout, top, W, H, fps):
    """(frames, ox, oy): the entrance as RGBA frames at `fps` (frame i at i / fps, the last one the still) and their
    top-left in the output. Every frame covers one rect: the union of all that any frame draws (the overshoot of an
    easing too), clipped to the output, so nothing is ever cut. Pop / drop / type move each word sprite over the static
    background (shown from the start); slide / punch / wipe move the composed still."""
    hs = {**DEFAULTS, **hs}
    entrance = hs['hook_in']
    lay = layers(hs, text, layout, top, W, H)
    n = _frame_count(entrance, len(lay.sprites), fps)
    k = lay.k
    bx, by, bw, bh = lay.box
    still = compose(lay)
    if entrance in PER_WORD:
        base = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        if lay.background:
            frames._composite(base, *lay.background)
        sprites = [(sp, sp.image.convert('RGBa')) for sp in lay.sprites]

        def frame(t):
            img = base.copy()
            for sp, pm in sprites:
                m = word_motion(entrance, t, sp.index)
                if _identity(m):
                    frames._composite(img, sp.image, sp.x, sp.y)
                elif m[4] > 0:
                    scale, dx, dy, deg, alpha = m
                    centre = (sp.image.width / 2, sp.image.height / 2)
                    _transform(img, pm, centre, (sp.x + centre[0] + dx * k, sp.y + centre[1] + dy * k), scale, deg, alpha)
            return _visible(img)
    else:
        still_pm = still.convert('RGBa')
        pad = math.ceil(3 * 6 * k) + 2           # room for the punch blur

        def frame(t):
            scale, dx, dy, alpha, blur, reveal = block_motion(entrance, t)
            if alpha <= 0 or reveal <= 0:
                return None
            if abs(scale - 1) < 1e-9 and blur <= 0 and dx == 0 and dy == 0:
                part = (still if alpha >= 1 else _fade(still_pm, alpha).convert('RGBA'), bx, by)
            else:
                src, centre = still_pm, (bw / 2, bh / 2)
                if blur > 0:
                    src = Image.new('RGBa', (bw + 2 * pad, bh + 2 * pad))
                    src.paste(still_pm, (pad, pad))
                    src, centre = src.filter(ImageFilter.GaussianBlur(blur * k)), (bw / 2 + pad, bh / 2 + pad)
                img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
                _transform(img, src, centre, (bx + bw / 2 + dx * k, by + bh / 2 + dy * k), scale, 0, alpha)
                part = _visible(img)
            if part is None or reveal >= 1:
                return part
            img, x, y = part                        # wipe: shown up to x = left + reveal * (W - 2 left), antialiased
            left = 0 if hs['hook_style'] == 'news' else 14 * k
            cover = np.clip(left + reveal * (W - 2 * left) - (x + np.arange(img.width)), 0, 1)
            a = np.array(img)
            a[..., 3] = (a[..., 3] * cover[None, :] + .5).astype(np.uint8)
            return _visible(Image.fromarray(a, 'RGBA'), x, y)
    parts = [frame(i / fps) for i in range(n - 1)] + [(still, bx, by)]
    shown = [p for p in parts if p]
    x0, y0 = min(x for _, x, _ in shown), min(y for _, _, y in shown)
    x1, y1 = max(x + im.width for im, x, _ in shown), max(y + im.height for im, _, y in shown)
    out = []
    for part in parts:
        img = Image.new('RGBA', (x1 - x0, y1 - y0), (0, 0, 0, 0))
        if part:
            img.paste(part[0], (part[1] - x0, part[2] - y0))
        out.append(img)
    return out, x0, y0


def _key(hs, text, layout, top, W, H, fps):
    look = {key: hs[key] for key in ('hook_style',) + KEYS}
    look['hook_size'] = round(float(look['hook_size']), 4)
    blob = json.dumps([VERSION, look, clean(text), layout, round(float(top), 4), W, H, round(float(fps), 4)], sort_keys=True)
    return hashlib.sha1(blob.encode('utf-8')).hexdigest()


def _replace(tmp, path):
    try:
        os.replace(tmp, path)
    except OSError:             # Windows: another export wrote this file first and its ffmpeg has it open; use that one
        if not path.is_file():
            raise


def render(hs, text, layout, top, W, H, fps, data):
    """HeadLayer(path, x, y, seconds): the cached entrance clip (.mov, qtrle with alpha) in `data`/heading_cache, drawn
    on a cache miss, its top-left in the output and its length. FFmpeg holds its last frame and fades it out.
    The clip's place and length are kept beside it (<sha1>.json): they depend on every frame drawn."""
    hs = {**DEFAULTS, **hs}
    folder = Path(data) / 'heading_cache'
    key = _key(hs, text, layout, top, W, H, fps)
    path, meta = folder / (key + '.mov'), folder / (key + '.json')
    if path.is_file():
        try:
            x, y, count = json.loads(meta.read_text(encoding='utf-8'))
            os.utime(path)
            return HeadLayer(str(path), x, y, count / fps)
        except (OSError, ValueError, TypeError):    # no or a broken note: draw it again
            pass
    frames_, ox, oy = draw(hs, text, layout, top, W, H, fps)
    folder.mkdir(parents=True, exist_ok=True)
    part = f'.{os.getpid()}.{threading.get_ident()}.part'
    tmp, tmp_meta = path.with_name(key + part), meta.with_name(key + '.json' + part)
    try:
        try:
            frames._encode(frames_, fps, tmp)
        except RuntimeError as error:               # frames words it for the facecam frame
            detail = str(error).split(': ', 1)[1] if ': ' in str(error) else ''
            raise RuntimeError('Could not write the heading clip' + (': ' + detail if detail else '.')) from error
        _replace(tmp, path)
        tmp_meta.write_text(json.dumps([ox, oy, len(frames_)]), encoding='utf-8')     # after the clip: never a note
        _replace(tmp_meta, meta)                                                       # without its clip
    finally:
        for p in (tmp, tmp_meta):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
    frames.prune(folder, keep=path)
    try:                        # a note whose clip was pruned goes too
        for p in folder.glob('*.json'):
            if not p.with_suffix('.mov').exists():
                p.unlink()
    except OSError:
        pass
    return HeadLayer(str(path), ox, oy, len(frames_) / fps)
