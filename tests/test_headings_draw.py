import unittest
import numpy as np
from PIL import Image
import headings, layouts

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


def inside(test, box, W, H):
    x, y, w, h = box
    test.assertTrue(x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= W and y + h <= H, (box, W, H))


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
                            box = headings.place(hs(look, hook_pos=pos, hook_size=size), TEXT, layout, .32, W, H)
                            with self.subTest(layout=layout, W=W, H=H, pos=pos, size=size, look=look):
                                inside(self, box, W, H)

    def test_long_text_fits(self):
        for text in ('A' * 30 + ' WORD WORD WORD', LONG):
            for look in headings.NEW_LOOKS:
                for W, H in ((1080, 1920), (1920, 1080)):
                    lay = headings.layers(hs(look, hook_size=1.4), text, 'stack', .32, W, H)
                    with self.subTest(text=text, look=look, W=W):
                        inside(self, lay.box, W, H)
                        self.assertLessEqual(len(lay.lines), 4)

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


if __name__ == '__main__':
    unittest.main()
