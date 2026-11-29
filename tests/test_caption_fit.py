import re,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import captions,caption_look

def words(text,step=.45):
    return [{'start':.3+i*step,'end':.7+i*step,'text':w} for i,w in enumerate(text.split())]

def dialogues(style,text,**kw):
    with tempfile.TemporaryDirectory() as d:
        a,_=captions.write(words(text),style,Path(d),'c',**kw)
        return [l for l in (Path(d)/a).read_text(encoding='utf-8').split('\n') if l.startswith('Dialogue')]

class Fit(unittest.TestCase):
    def test_long_line_is_shrunk(self):
        lines=dialogues('karaoke','UNBELIEVABLEEEEEEEE INCOMPREHENSIBLE',appearance={'caption_size':120})
        self.assertTrue(lines)
        for l in lines:
            m=re.match(r'Dialogue:[^{]*\{\\fscx(\d+)\\fscy(\d+)\\pos',l)
            self.assertTrue(m,l);self.assertLess(int(m.group(1)),100);self.assertEqual(m.group(1),m.group(2))
    def test_short_line_unchanged(self):
        lines=dialogues('karaoke','hi there')
        self.assertEqual(lines[0],r'Dialogue: 1,0:00:00.30,0:00:00.75,Main,,0,0,0,,{\pos(540,1450)\fs132\bord8\3c&H00000000&\shad3\4c&H80000000&}{\c&H0000E5FF&\fscx100\fscy100\t(0,110,\fscx110\fscy110)\t(110,230,\fscx100\fscy100)}HI{\fscx100\fscy100} {\c&H00FFFFFF&}THERE')
    def test_pop_growth_is_counted(self):
        font=captions.STYLE_FONTS['hormozi'];size=round(captions.STYLES['hormozi'][3]*captions.FONT_SCALE[font])
        safe=1080-100
        text='WWWWWWWWW'
        while caption_look.text_width(text,font,size)<safe*0.9:text+='W'
        # find a width that fits at 100% but not at 118%
        w=caption_look.text_width(text,font,size)
        while w*1.18<=safe and w<=safe:text+='W';w=caption_look.text_width(text,font,size)
        while w>safe:text=text[:-1];w=caption_look.text_width(text,font,size)
        self.assertLessEqual(w,safe);self.assertGreater(w*1.18,safe)
        for l in dialogues('hormozi',text):
            m=re.match(r'Dialogue:[^{]*\{\\fscx(\d+)',l)
            self.assertTrue(m,l);self.assertLess(int(m.group(1)),100)
    def test_below_floor_lands_between_25_and_50(self):
        for l in dialogues('karaoke','UNBELIEVABLEEEEEEEE INCOMPREHENSIBLE',appearance={'caption_size':120}):
            n=int(re.match(r'Dialogue:[^{]*\{\\fscx(\d+)',l).group(1))
            self.assertTrue(25<=n<50,n)
    def test_custom_caption_width_shrinks(self):
        font=captions.STYLE_FONTS['karaoke'];size=round(captions.STYLES['karaoke'][3]*captions.FONT_SCALE[font])
        text='W'
        while caption_look.text_width(text+'W',font,size)*1.18<=980:text+='W'
        self.assertGreater(caption_look.text_width(text,font,size)*1.18,756)   # too wide for 70 %
        for l in dialogues('karaoke',text):self.assertNotRegex(l,r'^Dialogue:[^{]*\{\\fscx')
        for l in dialogues('karaoke',text,appearance={'caption_width':70}):
            n=int(re.match(r'Dialogue:[^{]*\{\\fscx(\d+)',l).group(1))
            self.assertLess(n,100)
    def test_render_stays_inside(self):
        from PIL import Image
        import static_ffmpeg;static_ffmpeg.add_paths()
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            captions.write(words('UNBELIEVABLEEEEEEEE INCOMPREHENSIBLE'),'karaoke',d,'c',appearance={'caption_size':120})
            fd=captions.fontsdir(d)
            r=subprocess.run(['ffmpeg','-y','-f','lavfi','-i','color=black:s=1080x1920:d=1','-vf','ass=c.ass'+fd,'-ss','0.6','-frames:v','1','out.png'],cwd=d,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr[-800:])
            im=Image.open(d/'out.png').convert('L')
            px=im.load();W,H=im.size
            bright=sum(1 for y in range(H) for x in list(range(40))+list(range(W-40,W)) if px[x,y]>16)
            self.assertEqual(bright,0)
            self.assertTrue(im.crop((40,0,W-40,H)).getextrema()[1]>100,'caption not drawn')

if __name__=='__main__':unittest.main()
