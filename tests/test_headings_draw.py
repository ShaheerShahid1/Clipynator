import unittest
import numpy as np
from PIL import Image
import captions, headings, layouts

TEXT = 'Granny chases me in GTA VI?!'
LONG = 'Granny chased me through all of GTA VI and I lost every time'   # 60 characters


def hs(look, **extra):
    return headings.settings({'hook_style': look, **extra})


def rgb_of(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def share(img, rgb):
    a = np.asarray(img.convert('RGBA')).reshape(-1, 4).astype(int)
    a = a[a[:, 3] > 200]
    if not len(a):
        return 0.0
    return float((np.abs(a[:, :3] - np.array(rgb)) <= 40).all(1).mean())


def within(test, rect, W, H):
    x, y, w, h = rect
    test.assertTrue(x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= W and y + h <= H, (rect, W, H))


def fits(test, lay, look, W, H):
    """Everything drawn is on screen (the box itself is clipped, so check the parts): every sprite, and the background
    too except glass, whose soft shadow may run past the frame edge."""
    within(test, lay.box, W, H)
    parts = [(sp.image, sp.x, sp.y) for sp in lay.sprites] + ([lay.background] if lay.background and look != 'glass' else [])
    for img, x, y in parts:
        within(test, (x, y, img.width, img.height), W, H)


def widest_gap(img):
    """Widest run of fully transparent columns between drawn columns."""
    cols = np.asarray(img)[..., 3].max(0) > 0
    idx = np.flatnonzero(cols)
    return int(np.diff(idx).max() - 1) if len(idx) > 1 else 0


class Text(unittest.TestCase):
    def test_drawable(self):
        for text in ('Granny 🎮 GTA!', 'café ñ'):
            self.assertTrue(headings.drawable(text), text)
        for text in ('दादी GTA', 'Привет', '中文'):
            self.assertFalse(headings.drawable(text), text)

    def test_clean(self):
        text = 'Granny chases me in GTA VI and then she chases me again today'
        self.assertEqual(len(text), 61)
        out = headings.clean('  ' + text.replace(' ', '   ') + ' ')
        self.assertLessEqual(len(out), 60)
        self.assertTrue(text.startswith(out) and text[len(out)] == ' ', out)
        self.assertEqual(headings.clean('  a   b  '), 'a b')
        for t in (text, 'x' * 55 + ' abcd more', 'y' * 70, LONG, 'short one'):     # exactly as captions.hook_lines cuts
            self.assertEqual(headings.clean(t), captions.hook_lines(t, 999, 1)[0], t)

    def test_accent_index(self):
        words = ['GRANNY', 'CHASES', 'ME', 'IN', 'GTA', 'VI?!']
        self.assertEqual(headings.accent_index(words, ''), {0})
        self.assertEqual(headings.accent_index(words, 'granny'), {0})
        self.assertEqual(headings.accent_index(words, 'gta!'), {4})
        self.assertEqual(headings.accent_index(words, 'xyz'), set())
        self.assertEqual(headings.accent_index(['I', 'LOST', '3', 'KEYS'], ''), {2})


class Layout(unittest.TestCase):
    def test_positions(self):
        def y(layout='stack', pos='under_cam'):
            return headings.place(hs('impact2', hook_pos=pos), TEXT, layout, .32, 1080, 1920)
        self.assertEqual(y()[1], 659)
        self.assertEqual(y(pos='over_cam')[1], 72)
        self.assertEqual(y(pos='middle')[1], 1125)
        self.assertEqual(y('blur')[1], 260)
        self.assertEqual(y('side')[1], 260)
        box = y('bottom')
        self.assertEqual(box[1] + box[3], 1306 - 45)
        self.assertEqual(y('pip_tl')[1], 425)
        self.assertEqual(y('circle')[1], 461)

    def test_positions_every_layout(self):
        for layout, _, _ in layouts.CATALOG:
            for W, H in layouts.ASPECTS.values():
                for pos in headings.POSITIONS:
                    for size in (.7, 1.4):
                        for look in ('impact2', 'news', 'split'):
                            lay = headings.layers(hs(look, hook_pos=pos, hook_size=size), TEXT, layout, .32, W, H)
                            with self.subTest(layout=layout, W=W, H=H, pos=pos, size=size, look=look):
                                fits(self, lay, look, W, H)

    def test_long_text_fits(self):
        for text in ('A' * 30 + ' WORD WORD WORD', LONG):
            for look in headings.NEW_LOOKS:
                for W, H in ((1080, 1920), (1920, 1080)):
                    lay = headings.layers(hs(look, hook_size=1.4), text, 'stack', .32, W, H)
                    with self.subTest(text=text, look=look, W=W):
                        fits(self, lay, look, W, H)
                        self.assertLessEqual(len(lay.lines), 4)

    def test_glass_card_lands_at_position(self):
        # the card, not its soft shadow, sits at top_y (659 under the stack facecam), like the other looks
        img, x, y = headings.still(hs('glass'), TEXT, 'stack', .32, 1080, 1920)
        rows = np.flatnonzero((np.asarray(img)[..., 3] >= 150).any(1))
        self.assertEqual(y + rows[0], 659)
        self.assertLess(y, 659)                 # the shadow above the card is still drawn

    def test_case_rules(self):
        def lines(look):
            return headings.layers(hs(look), TEXT, 'stack', .32, 1080, 1920).lines
        self.assertEqual(lines('glass')[0][0], 'Granny')
        self.assertEqual(lines('impact2')[0][0], 'GRANNY')
        self.assertEqual(lines('split')[0], ['GRANNY', 'CHASES', 'ME'])
        self.assertEqual(lines('split')[1], ['in', 'GTA', 'VI?!'])

    def test_size_scales(self):
        # a short heading: a long one wraps into more, narrower lines when it is bigger
        for look in headings.NEW_LOOKS:
            small = headings.place(hs(look, hook_size=.7), 'GTA VI?!', 'stack', .32, 1080, 1920)
            big = headings.place(hs(look, hook_size=1.4), 'GTA VI?!', 'stack', .32, 1080, 1920)
            with self.subTest(look=look):
                self.assertGreater(big[3], small[3])
                if look != 'news':          # the strip is always the full width
                    self.assertGreater(big[2], small[2])


class Draw(unittest.TestCase):
    def test_every_look_draws(self):
        for look in headings.NEW_LOOKS:
            img, x, y = headings.still(hs(look), TEXT, 'stack', .32, 1080, 1920)
            box = headings.place(hs(look), TEXT, 'stack', .32, 1080, 1920)
            with self.subTest(look=look):
                self.assertEqual(img.mode, 'RGBA')
                self.assertEqual(img.size, box[2:])
                self.assertEqual((x, y), box[:2])
                self.assertGreater(np.asarray(img)[..., 3].max(), 200)

    def test_look_colours(self):
        c1, c2 = rgb_of(headings.DEFAULTS['hook_c1']), rgb_of(headings.DEFAULTS['hook_c2'])
        white = (255, 255, 255)

        def img(look):
            return headings.still(hs(look), TEXT, 'stack', .32, 1080, 1920)[0]
        im = img('impact2')
        self.assertGreater(share(im, c1), .01)
        self.assertGreater(share(im, white), .05)
        self.assertGreater(share(img('highlight'), c1), .3)
        alpha = np.asarray(img('glass'))[..., 3]
        self.assertGreater(((alpha >= 150) & (alpha <= 215)).mean(), .25)
        self.assertGreater(share(img('outline'), c2), .02)
        self.assertGreater(share(img('split'), c2), .2)
        self.assertEqual(headings.place(hs('news'), TEXT, 'stack', .32, 1080, 1920)[2], 1080)
        self.assertGreater(share(img('news'), white), .4)
        self.assertGreater(share(img('bubble'), white), .5)
        a = np.asarray(img('gradient')).astype(int)
        fifth = a.shape[1] // 5

        def mean(part):
            px = part.reshape(-1, 4)
            px = px[(px[:, 3] > 200) & (px[:, :3].max(1) >= 60)]
            return px[:, :3].mean(0)
        dist = lambda m, c: float(np.abs(m - np.array(c)).sum())
        left, right = mean(a[:, :fifth]), mean(a[:, -fifth:])
        self.assertLess(dist(left, c1), dist(left, c2))
        self.assertLess(dist(right, c2), dist(right, c1))

    def test_odd_texts(self):
        for look in headings.NEW_LOOKS:
            for text, key in (('🎮', ''), ('?!', ''), ('W' * 30, ''), ('🎮 GG', ''), (TEXT, 'nothere')):
                with self.subTest(look=look, text=text):
                    img, x, y = headings.still(hs(look, hook_key=key), text, 'stack', .32, 1080, 1920)
                    self.assertEqual(img.mode, 'RGBA')
            with self.assertRaisesRegex(ValueError, 'Heading text is empty.'):
                headings.layers(hs(look), '   ', 'stack', .32, 1080, 1920)

    def test_symbols_never_draw_boxes(self):
        # variation selector / joiner after text, and symbols Poppins has no glyph for (U+203C): no missing-glyph box, no blank
        texts = ('WOW \u00a9\ufe0f', 'WOW \u203c\ufe0f', 'WOW \u203c', 'I \u2764\ufe0f GTA', 'A\ufe0fB', 'GG \U0001F3AE\u200d')
        text_cmap, emoji_cmap = headings._cmap(str(headings.FONT)), headings._cmap(str(headings.frames.EMOJI))
        for text in texts:
            for word in text.split():
                for font, run, emo, adv in headings._runs(word, 90):
                    with self.subTest(text=text, run=run):
                        self.assertTrue(all(ord(ch) in (emoji_cmap if emo else text_cmap) for ch in run))
                        self.assertNotIn('\ufe0f', run)
                        self.assertNotIn('\u200d', run)
        for look in headings.NEW_LOOKS:
            for text in texts:
                lay = headings.layers(hs(look), text, 'blur', .32, 1080, 1920)
                with self.subTest(look=look, text=text):
                    self.assertLess(widest_gap(headings.compose(lay)), .6 * lay.F + 8 * lay.k)   # + outline's letter-spacing
        a = headings.still(hs('impact2'), 'A\ufe0fB', 'blur', .32, 1080, 1920)[0]
        b = headings.still(hs('impact2'), 'AB', 'blur', .32, 1080, 1920)[0]
        self.assertEqual(a.tobytes(), b.tobytes())

    def test_outline_accent_is_solid_even_in_white(self):
        # the accent word is a solid fill whatever its colour (white too), never the hollow ring
        def accent_pixels(c1):
            lay = headings.layers(hs('outline', hook_c1=c1, hook_key='granny'), TEXT, 'stack', .32, 1080, 1920)
            a = np.asarray(lay.sprites[0].image).astype(int)
            return (a[..., 3] > 200) & (np.abs(a[..., :3] - rgb_of(c1)).max(-1) <= 40)
        white, yellow = accent_pixels('#FFFFFF'), accent_pixels('#FFE600')
        self.assertLess((white != yellow).mean(), .005)          # only antialiased edge pixels may differ

if __name__ == '__main__':
    unittest.main()
