import unittest
from unittest import mock

import brands
import caption_look as cl
import captions


class CaptionLookTests(unittest.TestCase):
    def test_validate_ranges(self):
        bad=[{'caption_lines':3},{'caption_case':'title'},{'caption_width':59},{'caption_width':93},{'caption_outline_w':11},{'caption_outline_w':-1},
             {'caption_shadow':'big'},{'caption_shadow_d':11},{'caption_bg':'box'},{'caption_bg_c':'red'},{'caption_bg_c':'#12345'},{'caption_bg_a':19},
             {'caption_bg_a':101},{'caption_hl':'glow'},{'caption_in':'zoom'},{'caption_reveal':'all'},{'caption_width':'abc'},{'caption_width':80.5},
             {'caption_width':float('nan')}]
        for body in bad:
            with self.subTest(body=body):
                with self.assertRaises(ValueError):cl.validate(body)
        good=cl.validate({'caption_bg_c':'#ff00aa','caption_width':'80','caption_lines':'2','caption_outline_w':0,'caption_shadow':'soft','caption_bg_a':20,
                          'caption_in':'none','caption_hl':'under','caption_reveal':'spoken','caption_case':'lower','caption_bg':'word','caption_shadow_d':10,'other':1})
        self.assertEqual(good['caption_bg_c'],'#FF00AA')
        self.assertEqual(good['caption_width'],80)
        self.assertEqual(good['caption_lines'],2)
        self.assertNotIn('other',good)
        self.assertEqual(cl.validate({'caption_width':None,'caption_bg':''}),{})
        self.assertEqual(len(cl.KEYS),13)

    def test_presets_are_valid(self):
        self.assertEqual(set(cl.PRESETS),{'karaoke','tiktok','pill','bold','boxed','clean','softneon','comic','hype'})
        for name,preset in cl.PRESETS.items():
            with self.subTest(preset=name):
                self.assertIn(preset['caption_style'],captions.STYLE_NAMES)
                new=cl.validate(preset);old=brands.appearance(preset)
                for key,value in new.items():self.assertEqual(preset[key],value)
                for key,value in old.items():self.assertEqual(preset[key],value)
        self.assertEqual(cl.PRESETS['bold']['caption_style'],'hormozi')
        self.assertEqual(cl.PRESETS['softneon']['caption_style'],'softneon')
        self.assertEqual(cl.PRESETS['karaoke']['caption_max_words'],3)

    def test_width_measures_and_scales(self):
        self.assertGreater(cl.text_width('HELLO','Poppins Black',100),cl.text_width('HI','Poppins Black',100))
        self.assertLess(cl.fit_scale('A'*60,'Poppins Black',84,500),100)
        self.assertGreaterEqual(cl.fit_scale('A'*60,'Poppins Black',84,5),50)
        self.assertEqual(cl.fit_scale('HI','Poppins Black',84,500),100)
        self.assertIsNotNone(cl.text_width('x','No Such Font',84))
        self.assertEqual(cl.text_width('Hello','No Such Font',84),cl.text_width('Hello','Arial',84))
        cl.fit_scale('x','No Such Font',84,10)
        self.assertLess(cl.fit_scale('A'*20,'Poppins Black',84,500,grow=3.0),cl.fit_scale('A'*20,'Poppins Black',84,500))
        # libass sizes a font by its OS/2 win ascent+descent (1762/1000 em for Poppins Black), measured against real renders
        self.assertAlmostEqual(cl.pillow_size('Poppins Black',100),100*1000/1762,places=6)
        self.assertAlmostEqual(cl.pillow_size('Arial',100),100*2048/2288,places=6)

    def test_unmeasurable_falls_back(self):
        self.assertIsNone(cl.text_width('🎮🎮🎮','Poppins Black',84))
        self.assertIsNone(cl.text_width('你好','Poppins Black',84))
        self.assertEqual(cl.fit_scale('🎮🎮🎮','Poppins Black',84,5),100)
        self.assertEqual(cl.fit_scale('你好','Poppins Black',84,5),100)
        self.assertEqual(cl.fit_scale('','Poppins Black',84,5),100)

    def test_validate_rejects_booleans(self):
        for key in ('caption_lines','caption_width','caption_outline_w','caption_shadow_d','caption_bg_a'):
            for value in (True,False):
                with self.subTest(key=key,value=value):
                    with self.assertRaises(ValueError):cl.validate({key:value})

    def test_missing_dependency_is_not_swallowed(self):
        cl._CMAP_CACHE.clear()
        with mock.patch.dict('sys.modules',{'fontTools':None,'fontTools.ttLib':None}):
            with self.assertRaises(ImportError):cl.text_width('A','Poppins Black',84)
            with self.assertRaises(ImportError):cl.fit_scale('A','Poppins Black',84,5)

    def test_missing_font_file_is_unmeasurable(self):
        cl._CMAP_CACHE.clear()
        with mock.patch.object(cl,'_path',return_value=cl._FONTS_SRC/'nope.ttf'):
            self.assertIsNone(cl.text_width('A','Poppins Black',84))

    def test_corrupt_font_file_is_unmeasurable(self):
        # a truncated or garbage font (interrupted update/copy) must not break exports: the text counts as unmeasurable
        import tempfile
        from pathlib import Path
        good=cl._path('Poppins Black').read_bytes()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for name,data in (('cut.ttf',good[:3000]),('half.ttf',good[:len(good)//2]),('junk.ttf',b'not a font'*50)):
                bad=Path(d)/name;bad.write_bytes(data)
                with self.subTest(name=name),mock.patch.dict(cl._files(),{'Bad Font':bad}):
                    try:
                        self.assertIsNone(cl.text_width('HELLO','Bad Font',84))
                        self.assertEqual(cl.fit_scale('A'*80,'Bad Font',84,5),100)
                    finally:
                        for cache in (cl._CMAP_CACHE,cl._CELL_CACHE):cache.pop(str(bad),None)
                        for key in [k for k in cl._FONT_CACHE if k[0]==str(bad)]:del cl._FONT_CACHE[key]


if __name__=='__main__':unittest.main()
