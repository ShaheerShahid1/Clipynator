import re,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent));sys.path.insert(0,str(Path(__file__).resolve().parent))
import captions
from caption_sample import SAMPLE

def ass(style,appearance=None,words=None,**kw):
    with tempfile.TemporaryDirectory() as d:
        a,_=captions.write(words or SAMPLE,style,Path(d),'c',appearance=appearance,**kw)
        return (Path(d)/a).read_text(encoding='utf-8')

def dialogues(style,appearance=None,words=None,**kw):
    return [l for l in ass(style,appearance,words,**kw).split('\n') if l.startswith('Dialogue')]

def body(line):return line.split(',,0,0,0,,',1)[1] if ',,0,0,0,,' in line else line.split(',,',1)[1]
def visible(line):return re.sub(r'\{[^}]*\}','',body(line)).replace('\\N',' ')
def start(line):return line.split(',')[1]

class Looks(unittest.TestCase):
    def test_shadow_off_removes_style_shadow(self):
        text=ass('gta',{'caption_shadow':'off'})
        self.assertNotIn(r'\4c&H00FFCC00&',text);self.assertIn(r'\shad0',text)
    def test_shadow_hard_uses_outline_colour_and_distance(self):
        text=ass('karaoke',{'caption_shadow':'hard','caption_shadow_d':6})
        self.assertIn(r'\shad6\4a&H00&\4c&H00000000&',text)
    def test_shadow_soft_adds_blurred_layer(self):
        lines=dialogues('karaoke',{'caption_shadow':'soft','caption_shadow_d':5})
        back=[l for l in lines if l.startswith('Dialogue: 0,') and r'\blur8' in l]
        self.assertTrue(back);self.assertTrue(any(l.startswith('Dialogue: 1,') for l in lines))
        self.assertIn(r'\1a&H60&',back[0]);self.assertIn(r'\bord0',back[0])
        self.assertIn(r'\pos(540,1455)',back[0])
        self.assertNotIn(r'\c&H0000E5FF&',back[0])     # drawn black, not in the word colours
    def test_outline_width_scales_like_size(self):
        text=ass('karaoke',{'caption_outline_w':5})
        self.assertIn(r'\bord'+str(round(5*captions.FONT_SCALE['Poppins Black'])),text)
        self.assertIn(r'\bord0',ass('karaoke',{'caption_outline_w':0}))
    def test_two_lines(self):
        lines=dialogues('karaoke',{'caption_lines':2})
        self.assertTrue(lines)
        for l in lines:
            b=body(l)
            self.assertEqual(b.count(r'\N'),1,l)
            self.assertFalse(re.sub(r'\{[^}]*\}','',b).startswith(r'\N'));self.assertFalse(b.endswith(r'\N'))
        single=dialogues('karaoke',{'caption_lines':2},words=SAMPLE[:1])
        self.assertTrue(single);self.assertTrue(all(r'\N' not in l for l in single))
    def test_two_lines_group_twice_as_many_words(self):
        two=dialogues('karaoke',{'caption_lines':2})
        self.assertEqual(len([l for l in two if start(l)=='0:00:00.30']),1)
        self.assertEqual(visible(two[0]).split(),'GO ON IT IS SO FUN'.split()[:len(visible(two[0]).split())])
        self.assertGreaterEqual(len(visible(two[0]).split()),4)
    def test_case_override(self):
        w=[{'start':0,'end':.4,'text':'Granny'},{'start':.5,'end':.9,'text':'Wait'}]
        self.assertIn('Granny',ass('karaoke',{'caption_case':'normal'},words=w))
        self.assertIn('GRANNY',ass('tiktok',{'caption_case':'upper'},words=w))
        self.assertIn('granny',ass('karaoke',{'caption_case':'lower'},words=w))
    def test_bg_line_uses_boxed(self):
        lines=dialogues('karaoke',{'caption_bg':'line','caption_bg_c':'#102030','caption_bg_a':80})
        text=[l for l in lines if l.startswith('Dialogue: 1,')]
        self.assertTrue(text)
        for l in text:
            self.assertIn(',Boxed,',l);self.assertIn(r'\3c&H00302010&',l);self.assertIn(r'\3a&H33&',l)
    def test_bg_word_draws_one_box_per_word(self):
        lines=dialogues('karaoke',{'caption_bg':'word'})
        self.assertTrue(lines)
        first=[l for l in lines if start(l)=='0:00:00.30']
        text=[l for l in first if l.startswith('Dialogue: 1,')];boxes=[l for l in first if r'\p1' in l]
        self.assertEqual(len(text),1);self.assertEqual(len(boxes),len(visible(text[0]).split()))
        for b in boxes:self.assertTrue(b.startswith('Dialogue: 0,'))
        self.assertTrue(all(r'\an7\pos(' in b for b in boxes))
    def test_bg_word_missing_glyph_skips_boxes(self):
        w=[{'start':0,'end':.4,'text':'\u6f22\u5b57'},{'start':.5,'end':.9,'text':'ok'}]
        text=ass('karaoke',{'caption_bg':'word'},words=w)
        self.assertNotIn(r'\p1',text);self.assertIn('Dialogue: 1,',text)
    def test_hl_modes(self):
        first=lambda hl:[l for l in dialogues('karaoke',{'caption_hl':hl}) if start(l)=='0:00:00.30']
        pill=first('pill')
        self.assertTrue(any(l.startswith('Dialogue: 0,') and r'\p1' in l and r'\t(0,150,\alpha&H00&)' in l for l in pill))
        self.assertEqual(len([l for l in pill if r'\p1' in l]),1)
        self.assertIn(r'\c&H00000000&',[l for l in pill if l.startswith('Dialogue: 1,')][0])
        under=first('under');bars=[l for l in under if r'\p1' in l]
        self.assertEqual(len(bars),1);self.assertTrue(bars[0].startswith('Dialogue: 0,'));self.assertNotIn(r'\t(0,150',bars[0])
        scale=first('scale');self.assertIn(r'\fscx118\fscy118',scale[0]);self.assertFalse([l for l in scale if r'\p1' in l])
    def test_in_motion_tags(self):
        f=lambda m:dialogues('karaoke',{'caption_in':m})
        self.assertIn(r'\fscx40\fscy40\t(0,220,\fscx100\fscy100)',f('pop')[0])
        self.assertIn(r'\fad(250,0)',f('fade')[0]);self.assertIn(r'\blur3\t(0,250,\blur0)',f('fade')[0])
        self.assertTrue(re.search(r'\\move\(540,\d+,540,1450,0,250\)',f('slide')[0]))
        bounce=f('bounce');self.assertTrue(re.search(r'\\move\(540,\d+,540,\d+,0,250\)',bounce[0]))
        self.assertTrue(any(re.search(r'\\move\(540,\d+,540,1450,0,100\)',l) for l in bounce))
        none=f('none')[0]
        for tag in (r'\move',r'\fad',r'\t('):self.assertNotIn(tag,none)
    def test_in_and_reveal_override_anim(self):
        lines=[l for l in dialogues('karaoke',{'caption_reveal':'spoken','caption_in':'none'},anim='full_line') if l.startswith('Dialogue: 1,')]
        self.assertEqual([visible(l) for l in lines[:3]],['GO ON IT']*3)      # words keep their space; unspoken ones are transparent
        self.assertEqual([l.count(r'\alpha&HFF&') for l in lines[:3]],[2,1,0])
        line=dialogues('karaoke',{'caption_reveal':'line'},anim='build_up')
        self.assertEqual(visible(line[0]),'GO ON IT')
    def test_no_new_keys_is_identical(self):
        for style in ('karaoke','gta','pill','hormozi','clean'):
            expected=(Path(__file__).parent/'fixtures'/'captions_before'/(style+'.ass')).read_text(encoding='utf-8')
            self.assertEqual(ass(style),expected,style)
    def test_width_key_alone_keeps_old_events(self):
        self.assertEqual(ass('karaoke',{'caption_width':92}),ass('karaoke'))

class FixRound1(unittest.TestCase):
    def test_line_fade_only_on_first_event(self):
        lines=[l for l in dialogues('karaoke',{'caption_in':'fade','caption_reveal':'line'}) if l.startswith('Dialogue: 1,')]
        group=[l for l in lines if start(l)<'0:00:01.65']
        self.assertEqual(len(group),3)
        self.assertIn(r'\fad(250,0)',group[0])
        for l in group[1:]:self.assertNotIn(r'\fad(250,0)',l)
    def test_spoken_reveal_keeps_space(self):
        lines=dialogues('karaoke',{'caption_reveal':'spoken','caption_in':'none','caption_bg':'word'})
        text=[l for l in lines if l.startswith('Dialogue: 1,')][:3]
        self.assertEqual({visible(l) for l in text},{'GO ON IT'})
        self.assertEqual({re.search(r'\\pos\(\d+,\d+\)',l).group(0) for l in text},{r'\pos(540,1450)'})
        self.assertEqual([l.count(r'\alpha&HFF&') for l in text],[2,1,0])
        def boxes(s):return [l for l in lines if r'\p1' in l and start(l)==s]
        first=boxes('0:00:00.30')
        self.assertEqual(len(first),3);self.assertEqual(sum(r'\1a&HFF&' in b for b in first),2)
        where=lambda bs:[re.search(r'\\pos\((\d+),',b).group(1) for b in bs]
        self.assertEqual(where(first),where(boxes('0:00:00.75')))
    def test_style_pop_is_reset(self):
        lines=[l for l in dialogues('karaoke',{'caption_bg':'word'}) if l.startswith('Dialogue: 1,')]
        self.assertTrue(lines)
        for l in lines:
            self.assertRegex(l,r'\\t\(110,230,\\fscx100\\fscy100\)\}[A-Z]+\{\\fscx100\\fscy100\}')
    def test_soft_shadow_copy_keeps_alpha_and_blur_with_fade(self):
        lines=dialogues('karaoke',{'caption_shadow':'soft','caption_in':'fade','caption_reveal':'spoken'})
        back=[l for l in lines if l.startswith('Dialogue: 0,')]
        self.assertTrue(back)
        for l in back:
            self.assertNotIn(r'\alpha&H00&',l);self.assertNotIn(r'\blur0',l);self.assertNotIn(r'\blur3',l)
        self.assertNotIn(r'\1a&H00&',back[0])
        self.assertRegex(back[0],r'\\t\(0,250,\\1a&H60&[^)]*\\blur8\)')
    def test_hard_shadow_is_opaque(self):
        self.assertIn(r'\4a&H00&',ass('karaoke',{'caption_shadow':'hard'}))
    def test_in_animates_each_word_of_one_by_one(self):
        lines=[l for l in dialogues('karaoke',{'caption_in':'pop'},anim='one_by_one') if l.startswith('Dialogue: 1,')]
        self.assertTrue(all(r'\fscx40' in l for l in lines[:3]))

class FinalReviewFixes(unittest.TestCase):
    def test_pill_on_unmeasurable_line_falls_back_to_colour(self):
        # emoji / a script the font lacks: no pill can be measured, so the spoken word must not turn black over the black outline
        for text in ('so 🎮 fun','so 你好 fun'):      # one caption group each
            w=[{'start':i*.5,'end':i*.5+.4,'text':t} for i,t in enumerate(text.split())]
            with self.subTest(text=text):
                lines=dialogues('karaoke',{'caption_hl':'pill'},words=w)
                text_lines=[l for l in lines if l.startswith('Dialogue: 1,')]
                self.assertTrue(text_lines)
                self.assertFalse([l for l in lines if r'\p1' in l])
                for l in text_lines:
                    self.assertNotIn(r'\c&H00000000&',l)
                    self.assertIn(r'\c&H0000E5FF&',l)      # the spoken word keeps the highlight colour
        # a measurable line still gets its pill and the black word on it
        pill=dialogues('karaoke',{'caption_hl':'pill'},words=[{'start':0,'end':.4,'text':'so'},{'start':.5,'end':.9,'text':'fun'}])
        self.assertTrue([l for l in pill if r'\p1' in l])
        self.assertIn(r'\c&H00000000&',[l for l in pill if l.startswith('Dialogue: 1,')][0])

    def test_spoken_fade_keeps_bar_alpha(self):
        lines=[l for l in dialogues('karaoke',{'caption_in':'fade','caption_reveal':'spoken','caption_bg':'line','caption_bg_a':80}) if l.startswith('Dialogue: 1,')]
        self.assertTrue(lines)
        for l in lines:
            self.assertNotIn(r'\alpha&H00&',l)
            self.assertEqual(set(re.findall(r'\\3a(&H[0-9A-F]+&)',l)),{'&H33&'})      # the bar keeps the chosen opacity
            self.assertNotRegex(l,r'\\4a&H00&')
        self.assertIn(r'\1a&HFF&',lines[0]);self.assertIn(r'\t(0,250,\1a&H00&',lines[0])

    def test_spoken_fade_without_bar_settles_on_style_alpha(self):
        lines=[l for l in dialogues('karaoke',{'caption_in':'fade','caption_reveal':'spoken'}) if l.startswith('Dialogue: 1,')]
        self.assertTrue(lines)
        for l in lines:self.assertNotIn(r'\alpha&H00&',l)
        # outline and shadow fade in with the word and settle on the style's own values (Main: outline solid, shadow &H99&)
        self.assertIn(r'\t(0,250,\1a&H00&\3a&H00&\4a&H99&',lines[0])

if __name__=='__main__':unittest.main()
