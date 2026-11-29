import subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock
import numpy as np
from PIL import Image
import captions, frames, headings, layouts

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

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


class Motion(unittest.TestCase):
    def assertTuple(self, got, want, places=6):
        self.assertEqual(len(got), len(want), got)
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=places, msg=(got, want))

    def test_bezier(self):
        b = headings.bezier
        self.assertEqual(b(.2, 1.6, .4, 1, 0), 0)
        self.assertEqual(b(.2, 1.6, .4, 1, 1), 1)
        self.assertEqual(b(.2, 1.6, .4, 1, -.5), 0)
        self.assertEqual(b(.2, 1.6, .4, 1, 1.5), 1)
        peak = max(b(.2, 1.6, .4, 1, i / 1000) for i in range(1001))
        self.assertTrue(1.10 < peak < 1.12, peak)
        self.assertLess(abs(b(0, 0, .58, 1, .5) - .6846), .001)

    def test_word_motion(self):
        m = headings.word_motion
        self.assertTuple(m('pop', 0, 0), (.2, 0, 0, 0, 0))
        self.assertTuple(m('pop', .45, 0), (1, 0, 0, 0, 1))
        scale, *_, alpha = m('pop', .07, 1)
        self.assertAlmostEqual(scale, .2)
        self.assertEqual(alpha, 0)
        self.assertTuple(m('pop', 0, 3), (.2, 0, 0, 0, 0))             # before its delay: the start state
        self.assertTuple(m('drop', 0, 0), (1, 0, -60, -8, 0))
        self.assertTuple(m('drop', .55, 0), (1, 0, 0, 0, 1))
        self.assertEqual(m('type', .109, 0)[4], 0)
        self.assertEqual(m('type', .11, 0)[4], 1)
        self.assertEqual(m('type', .21, 1)[4], 0)
        self.assertEqual(m('type', .22, 1)[4], 1)
        for entrance in ('slide', 'punch', 'wipe'):
            self.assertEqual(m(entrance, .1, 2), (1, 0, 0, 0, 1))

    def test_block_motion(self):
        m = headings.block_motion
        self.assertTuple(m('slide', 0), (1, 0, 40, 0, 0, 1))
        self.assertTuple(m('slide', .5), (1, 0, 0, 1, 0, 1))
        self.assertTuple(m('punch', 0), (2.2, 0, 0, 0, 6, 1))
        self.assertTuple(m('punch', .4), (1, 0, 0, 1, 0, 1))
        self.assertEqual(m('wipe', 0)[5], 0)
        self.assertEqual(m('wipe', .6)[5], 1)
        for entrance in ('pop', 'drop', 'type'):
            self.assertEqual(m(entrance, .1), (1, 0, 0, 1, 0, 1))

    def test_entrance_seconds(self):
        want = {'pop': .8, 'drop': .9, 'type': .66, 'slide': .5, 'punch': .4, 'wipe': .6}
        for entrance, seconds in want.items():
            self.assertLess(abs(headings.entrance_seconds(entrance, 6) - seconds), 1e-9, entrance)


def drawn(look, entrance, text=TEXT, fps=30, W=1080, H=1920, layout='stack', **extra):
    return headings.draw(hs(look, hook_in=entrance, **extra), text, layout, .32, W, H, fps)


class Animate(unittest.TestCase):
    def test_frame_count(self):
        self.assertEqual(len(drawn('glass', 'pop')[0]), 25)
        self.assertEqual(len(drawn('glass', 'pop', fps=60)[0]), 49)
        self.assertEqual(len(drawn('impact2', 'punch')[0]), 13)                 # .4 * 30 + 1

    def test_last_frame_is_still(self):
        for look in headings.NEW_LOOKS:
            for entrance in ('pop', 'punch'):
                with self.subTest(look=look, entrance=entrance):
                    frames_, ox, oy = drawn(look, entrance)
                    img, x, y = headings.still(hs(look, hook_in=entrance), TEXT, 'stack', .32, 1080, 1920)
                    for im in frames_:
                        self.assertEqual((im.mode, im.size), ('RGBA', frames_[0].size))
                    last = frames_[-1].crop((x - ox, y - oy, x - ox + img.width, y - oy + img.height))
                    diff = np.abs(np.asarray(last).astype(int) - np.asarray(img).astype(int))
                    self.assertLessEqual(diff.max(), 2)
                    rest = np.asarray(frames_[-1])[..., 3].astype(int).sum() - np.asarray(last)[..., 3].astype(int).sum()
                    self.assertEqual(rest, 0)       # nothing outside the still's box

    def test_first_frame(self):
        for entrance in ('pop', 'type', 'slide', 'punch'):
            with self.subTest(entrance=entrance):
                self.assertEqual(np.asarray(drawn('impact2', entrance)[0][0])[..., 3].max(), 0)
        first = drawn('highlight', 'pop')[0][0]
        self.assertGreater(share(first, rgb_of(headings.DEFAULTS['hook_c1'])), .2)
        self.assertEqual(share(first, (0, 0, 0)), 0)

    def test_split_label_shadow_enters_with_the_label(self):
        # ruling R4: no label shadow before the label pops in (split has no static background)
        for entrance in ('pop', 'drop', 'type'):
            with self.subTest(entrance=entrance):
                self.assertEqual(np.asarray(drawn('split', entrance)[0][0])[..., 3].max(), 0)

    def test_words_enter_in_order(self):
        # type: word 0 shows at .11 s (frame 4 at 30 fps) exactly as in the still, the others are still hidden
        lay = headings.layers(hs('impact2', hook_in='type'), TEXT, 'stack', .32, 1080, 1920)
        frames_, ox, oy = drawn('impact2', 'type')
        self.assertEqual(np.asarray(frames_[3])[..., 3].max(), 0)
        only = headings.compose(lay._replace(sprites=lay.sprites[:1]))
        x, y, w, h = lay.box
        got = frames_[4].crop((x - ox, y - oy, x - ox + w, y - oy + h))
        self.assertEqual(got.tobytes(), only.tobytes())

    def test_wipe_reveals_left_to_right(self):
        frames_, ox, oy = drawn('impact2', 'wipe')
        cols = np.flatnonzero(np.asarray(frames_[len(frames_) // 2])[..., 3].max(0) > 0)
        full = np.flatnonzero(np.asarray(frames_[-1])[..., 3].max(0) > 0)
        self.assertEqual(np.asarray(frames_[0])[..., 3].max(), 0)
        self.assertEqual(cols[0], full[0])
        self.assertLess(cols[-1], full[-1] - 50)

    def test_no_frame_loses_pixels(self):
        # the rect is the union of every frame: the drop / pop overshoot (words below their place, wide words grown past
        # .15F) is never cut. Reference: the same sprites moved on a canvas with 400 px of room on every side.
        W, H, room = 1080, 1920, 400
        for look in ('impact2', 'outline'):
            for entrance in ('pop', 'drop'):
                for text in ('Unbelievable comeback incoming', TEXT):
                    h = hs(look, hook_in=entrance, hook_pos='middle')
                    lay = headings.layers(h, text, 'stack', .32, W, H)
                    frames_, ox, oy = headings.draw(h, text, 'stack', .32, W, H, 30)
                    for i, im in enumerate(frames_):
                        ref = Image.new('RGBA', (W + 2 * room, H + 2 * room), (0, 0, 0, 0))
                        for sp in lay.sprites:
                            scale, dx, dy, deg, alpha = headings.word_motion(entrance, i / 30, sp.index)
                            c = (sp.image.width / 2, sp.image.height / 2)
                            at = (sp.x + room + c[0] + dx * lay.k, sp.y + room + c[1] + dy * lay.k)
                            headings._transform(ref, sp.image.convert('RGBa'), c, at, scale, deg, alpha)
                        want = int((np.asarray(ref)[..., 3] > 8).sum())
                        got = int((np.asarray(im)[..., 3] > 8).sum())
                        with self.subTest(look=look, entrance=entrance, text=text, frame=i):
                            self.assertLessEqual(abs(got - want), .01 * want + 20, (got, want))
                    if entrance == 'drop':      # the words go below their place before they settle
                        self.assertGreater(oy + frames_[0].height, lay.box[1] + lay.box[3] + 10)

    def test_overlay_inside_output(self):
        for W, H in ((1080, 1920), (1920, 1080)):
            for pos in ('middle', 'over_cam'):
                with self.subTest(W=W, pos=pos):
                    frames_, ox, oy = drawn('impact2', 'punch', W=W, H=H, hook_pos=pos, hook_size=1.4)
                    w, h = frames_[0].size
                    self.assertTrue(ox >= 0 and oy >= 0 and ox + w <= W and oy + h <= H, (ox, oy, w, h))

    def test_cache(self):
        real = headings.draw

        def encode(frames_, fps, path):
            Path(path).write_bytes(b'mov')
        with tempfile.TemporaryDirectory() as data, mock.patch.object(headings, 'draw', side_effect=real) as draw, \
                mock.patch.object(frames, '_encode', side_effect=encode):
            a = headings.render(hs('impact2'), TEXT, 'stack', .32, 1080, 1920, 30, data)
            b = headings.render(hs('impact2'), TEXT, 'stack', .32, 1080, 1920, 30, data)
            self.assertEqual(draw.call_count, 1)
            self.assertEqual(a, b)
            self.assertEqual(Path(a.path).parent, Path(data) / 'heading_cache')
            self.assertEqual(a.seconds, 25 / 30)
            frames_, ox, oy = real(hs('impact2'), TEXT, 'stack', .32, 1080, 1920, 30)
            self.assertEqual((a.x, a.y), (ox, oy))
            paths = {a.path}
            for look, text, fps in ((hs('impact2'), TEXT, 60), (hs('impact2'), 'Other text', 30),
                                    (hs('impact2', hook_c1='#00FF00'), TEXT, 30)):
                paths.add(headings.render(look, text, 'stack', .32, 1080, 1920, fps, data).path)
            self.assertEqual(len(paths), 4)
            self.assertEqual(draw.call_count, 4)
            self.assertEqual(sorted(p.suffix for p in (Path(data) / 'heading_cache').iterdir()), ['.json'] * 4 + ['.mov'] * 4)
            Path(a.path).with_suffix('.json').unlink()          # a clip without its note is drawn again
            self.assertEqual(headings.render(hs('impact2'), TEXT, 'stack', .32, 1080, 1920, 30, data), a)
            self.assertEqual(draw.call_count, 5)

    @unittest.skipUnless(FFMPEG, 'needs ffmpeg')
    def test_render_writes_mov(self):
        with tempfile.TemporaryDirectory() as data:
            layer = headings.render(hs('split', hook_in='drop'), TEXT, 'stack', .32, 1080, 1920, 30, data)
            self.assertTrue(layer.path.endswith('.mov'))
            out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                                  'stream=nb_read_frames,pix_fmt', '-of', 'csv=p=0', layer.path], capture_output=True, text=True)
            fmt, count = out.stdout.strip().split(',')
            n = len(headings.draw(hs('split', hook_in='drop'), TEXT, 'stack', .32, 1080, 1920, 30)[0])
            self.assertEqual(int(count), n)
            self.assertEqual(fmt, 'argb')
            self.assertAlmostEqual(layer.seconds, n / 30)

if __name__ == '__main__':
    unittest.main()
