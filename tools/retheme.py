"""One-off: move every hard-coded colour in the stylesheets from the NeonClipping neon palette to the Clipynator palette.

Colours are hard-coded ~570 times, so instead of hand-editing each one this maps them by family and keeps each colour's lightness
(so contrast stays as designed):
  near-grey or purple-tinted darks/lights  -> cool neutral (hue 222, low saturation)
  pink / magenta / purple / pink-red       -> accent orange-red (hue 14)
  cyan                                     -> sky blue (hue 205)
  neon lime                                -> green (hue 150)
  everything else (yellow, orange, ...)    -> unchanged
Caption colours live in JS/Python (they are part of the video) and are not touched.
Run from the repo root:  python tools/retheme.py
"""
import colorsys
import re
import sys
from pathlib import Path

FILES = ['style.css', 'composer.css', 'editor.css', 'modes.css', 'right-bar.css', 'campaigns.css', 'youtube-feed.css']


def remap(r, g, b):
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    deg = h * 360
    if s < 0.18 or l < 0.2 or l > 0.92 or (s < 0.32 and l > 0.5):
        h2, s2 = 222, min(s, 0.12)
    elif deg >= 245 or deg < 8:
        h2, s2 = 14, max(s, 0.85)
    elif 160 <= deg < 200:
        h2, s2 = 205, s
    elif 60 <= deg < 120:
        h2, s2 = 150, min(s, 0.75)
    else:
        return r, g, b
    r2, g2, b2 = colorsys.hls_to_rgb(h2 / 360, l, s2)
    return round(r2 * 255), round(g2 * 255), round(b2 * 255)


def hex_sub(m):
    v = m.group(1)
    if len(v) in (3, 4):
        v = ''.join(c * 2 for c in v)
    alpha = v[6:] if len(v) == 8 else ''
    r, g, b = (int(v[i:i + 2], 16) for i in (0, 2, 4))
    return '#%02x%02x%02x' % remap(r, g, b) + alpha


def rgb_sub(m):
    r, g, b = (int(x) for x in m.group(2, 3, 4))
    r, g, b = remap(r, g, b)
    return f'{m.group(1)}({r},{g},{b}{m.group(5)}'


def run(root):
    for name in FILES:
        p = root / name
        text = p.read_text(encoding='utf-8')
        out = re.sub(r'#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b', hex_sub, text)
        out = re.sub(r'(rgba?)\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(\)|,[^)]*\))', rgb_sub, out)
        p.write_text(out, encoding='utf-8')
        print(name, 'done')


if __name__ == '__main__':
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
