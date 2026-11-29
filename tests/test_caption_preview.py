import re,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import captions

def words(text,step=.45):
    return [{'start':.3+i*step,'end':.7+i*step,'text':w} for i,w in enumerate(text.split())]

class Preview(unittest.TestCase):
    def test_preview_matches_write_scale(self):
        text='UNBELIEVABLEEEEEEEE INCOMPREHENSIBLE';look={'caption_size':120}
        p=captions.preview(words(text),'karaoke','highlight',look)
        with tempfile.TemporaryDirectory() as d:
            a,_=captions.write(words(text),'karaoke',Path(d),'c',appearance=look)
            lines=[l for l in (Path(d)/a).read_text(encoding='utf-8').split('\n') if l.startswith('Dialogue')]
        n=int(re.match(r'Dialogue:[^{]*\{\\fscx(\d+)',lines[0]).group(1))
        self.assertEqual(len(p['scale']),len(p['groups']))
        self.assertEqual(p['scale'][0],n);self.assertLess(n,100)
    def test_preview_new_fields(self):
        look={'caption_lines':2,'caption_case':'lower','caption_width':80,'caption_outline_w':6,'caption_shadow':'hard','caption_shadow_d':5,
              'caption_bg':'word','caption_bg_c':'#112233','caption_bg_a':60,'caption_hl':'pill','caption_in':'bounce','caption_reveal':'spoken'}
        p=captions.preview(words('one two three four'),'karaoke','highlight',look)
        self.assertEqual((p['outline_w'],p['shadow_mode'],p['shadow_d'],p['bg'],p['bg_color'],p['bg_alpha'],p['hl'],p['anim_in'],p['reveal'],p['lines'],p['case']),
                         (6,'hard',5,'word','#112233',60,'pill','bounce','spoken',2,'lower'))
        self.assertEqual(p['safe_width'],864)
    def test_case_normal_is_mixed(self):
        self.assertEqual(captions.preview(words('a b'),'karaoke','highlight',{'caption_case':'normal'})['case'],'mixed')
    def test_preview_defaults(self):
        p=captions.preview(words('hi there'),'karaoke')
        self.assertEqual((p['shadow_mode'],p['bg'],p['hl'],p['reveal'],p['lines'],p['safe_width']),('style','none','color','line',1,980))
        self.assertEqual(p['scale'],[100]*len(p['groups']))
        self.assertEqual(p['anim_in'],'style')
    def test_reveal_follows_caption_anim_when_unset(self):
        self.assertEqual(captions.preview(words('a b c'),'karaoke','build_up')['reveal'],'spoken')
        self.assertEqual(captions.preview(words('a b c'),'karaoke','full_line')['reveal'],'line')

    def test_motion_and_size_fields(self):
        p=captions.preview(words('a b c'),'karaoke','highlight',{'caption_size':60})
        self.assertEqual((p['em'],p['font_scale'],p['pop'],p['anim']),(round(60*captions.FONT_SCALE['Poppins Black']),captions.FONT_SCALE['Poppins Black'],110,'highlight'))
        self.assertEqual(captions.preview(words('a b'),'tiktok','build_up')['pop'],0)
        self.assertEqual(captions.preview(words('a b'),'tiktok','highlight',{'caption_reveal':'spoken'})['anim'],'build_up')
    def test_reveal_set_keeps_the_spoken_word_lit(self):
        # write() lights the spoken word whenever caption_reveal is set, even for the clean style's whole-line look
        self.assertFalse(captions.preview(words('a b'),'clean')['highlight'])
        self.assertTrue(captions.preview(words('a b'),'clean','highlight',{'caption_reveal':'line'})['highlight'])

    def test_background_opacity_default_matches_write(self):
        import caption_look
        look={'caption_bg':'line'}
        p=captions.preview(words('one two'),'karaoke','highlight',look)
        self.assertEqual(p['bg_alpha'],caption_look.BG_ALPHA)
        with tempfile.TemporaryDirectory() as d:
            a,_=captions.write(words('one two'),'karaoke',Path(d),'c',appearance=look)
            body=(Path(d)/a).read_text(encoding='utf-8')
        self.assertIn('\\3a'+captions._opacity_hex(p['bg_alpha']),body)

if __name__=='__main__':unittest.main()
