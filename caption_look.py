"""Caption look settings (keys, validation, presets) and text measuring used to keep caption lines inside the frame."""
import math
import os
import re
from pathlib import Path

KEYS=('caption_lines','caption_case','caption_width','caption_outline_w','caption_shadow','caption_shadow_d',
      'caption_bg','caption_bg_c','caption_bg_a','caption_hl','caption_in','caption_reveal','caption_star')
_CHOICES={'caption_case':('upper','normal','lower'),'caption_shadow':('off','soft','hard'),'caption_bg':('none','line','word'),
          'caption_hl':('color','pill','under','scale'),'caption_in':('pop','bounce','fade','slide','none'),'caption_reveal':('line','spoken')}
_RANGES={'caption_lines':(1,2),'caption_width':(60,92),'caption_outline_w':(0,10),'caption_shadow_d':(0,10),'caption_bg_a':(20,100)}
BG_ALPHA=75   # background opacity % when caption_bg_a is not set: write() burns it in, preview() reports it
_LABELS={'caption_lines':'Caption lines','caption_width':'Caption width','caption_outline_w':'Outline width','caption_shadow_d':'Shadow distance','caption_bg_a':'Background opacity'}

def new_clip_defaults(opts,creator=False):
    """A copy of `opts` for a NEW clip: shadow off unless the opts already set one. Never use it to re-edit an existing clip.
    creator=True: `opts` come from a creator's saved style. One saved before the caption look controls (none of KEYS set) is
    returned unchanged, so it keeps the style's own shadow until it is saved again."""
    out=dict(opts)
    if creator and all(out.get(k) in (None,'') for k in KEYS):return out
    if out.get('caption_shadow') in (None,''):out['caption_shadow']='off'
    return out

def validate(body):
    """The new caption keys present (and not empty) in `body`, normalised; ValueError with a plain message for a bad value."""
    result={}
    for key in KEYS:
        value=body.get(key)
        if value in (None,''):continue
        if key in _CHOICES:
            if value not in _CHOICES[key]:raise ValueError(f"{key.replace('caption_','Caption ').replace('_',' ')} must be one of: {', '.join(_CHOICES[key])}.")
        elif key=='caption_star':
            if not isinstance(value,bool):raise ValueError('Star-censoring must be on or off.')
        elif key=='caption_bg_c':
            if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):raise ValueError('Choose a six-digit background colour.')
            value=value.upper()
        else:
            lo,hi=_RANGES[key]
            if isinstance(value,bool):raise ValueError(f'{_LABELS[key]} must be a whole number {lo}–{hi}.')
            try:number=float(value)
            except (TypeError,ValueError):raise ValueError(f'{_LABELS[key]} must be a whole number {lo}–{hi}.')
            if not math.isfinite(number) or number!=int(number) or not lo<=number<=hi:raise ValueError(f'{_LABELS[key]} must be a whole number {lo}–{hi}.')
            value=int(number)
        result[key]=value
    return result

def _preset(style,case,ow,shadow,bg,hl,anim,words,color='#FFFFFF',active='#FFE600',outline='#000000'):
    return {'caption_style':style,'caption_case':case,'caption_outline_w':ow,'caption_shadow':shadow,'caption_bg':bg,'caption_hl':hl,'caption_in':anim,
            'caption_reveal':'line','caption_max_words':words,'caption_color':color,'caption_active':active,'caption_outline':outline}

# Values from the design mockup's PRESETS (the mockup's 'neon' is the softneon style, 'bold' is the hormozi style).
PRESETS={
 'karaoke':_preset('karaoke','upper',5,'off','none','color','pop',3),
 'tiktok':_preset('tiktok','normal',3,'soft','none','color','fade',4,active='#69EAAA'),
 'pill':_preset('pill','normal',3,'off','none','pill','pop',3,active='#69EAAA'),
 'bold':_preset('hormozi','upper',7,'hard','none','scale','bounce',2,active='#FF3D6E'),
 'boxed':_preset('boxed','normal',0,'off','line','color','slide',4),
 'clean':_preset('clean','normal',2,'soft','none','under','fade',5,active='#FFFFFF'),
 'softneon':_preset('softneon','upper',2,'soft','none','color','fade',3,color='#E9FBFF',active='#39F3FF',outline='#0A2A44'),
 'comic':_preset('comic','upper',6,'hard','none','scale','bounce',3,color='#FFE600',active='#FFFFFF'),
 # Hype: white line + a keyword line in a colour that changes every group (captions.HYPE_ACCENTS), glow, swears starred
 'hype':{**_preset('hype','upper',3,'off','none','color','pop',3,color='#FFFFFF',active='#B266FF',outline='#000000'),'caption_lines':2,'caption_star':True},
}

# ---- measuring. Only the bundled fonts/*.ttf and the system Arial are measurable; any other font name measures as Arial.
_FONTS_SRC=Path(__file__).resolve().parent/'fonts'
_ARIAL=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arialbd.ttf'
_FILES=None
_FONT_CACHE={}
_CMAP_CACHE={}
_CELL_CACHE={}

def _files():
    global _FILES
    if _FILES is None:
        from PIL import ImageFont
        files={}
        for f in sorted(_FONTS_SRC.glob('*.ttf')):
            try:fam,sty=ImageFont.truetype(str(f),20).getname()
            except OSError:continue
            files[fam if sty=='Regular' else f'{fam} {sty}']=f
        files['Arial']=_ARIAL
        _FILES=files
    return _FILES

def _path(font):
    files=_files()
    return files.get(font) or files['Arial']

def _font(font,size):
    """Cached ImageFont for `font` (Arial when unknown) at `size`; OSError when the file is missing."""
    from PIL import ImageFont
    path=str(_path(font));key=(path,size)
    if key not in _FONT_CACHE:_FONT_CACHE[key]=ImageFont.truetype(path,size)
    return _FONT_CACHE[key]

def _has_glyphs(font,text):
    from fontTools.ttLib import TTFont
    path=str(_path(font))
    if path not in _CMAP_CACHE:
        with open(path,'rb') as f,TTFont(f,lazy=True) as tt:_CMAP_CACHE[path]=frozenset(tt['cmap'].getBestCmap())      # own handle: closed even for a corrupt font
    cmap=_CMAP_CACHE[path]
    return all(ch.isspace() or ord(ch) in cmap for ch in text)

def _cell_ratio(font):
    """Line height libass divides Fontsize by, per em: the OS/2 win ascent+descent when the font has them (measured against real
    libass renders of every bundled font), else Pillow's ascent+descent."""
    path=str(_path(font))
    if path not in _CELL_CACHE:
        from fontTools.ttLib import TTFont
        ratio=None
        try:
            with open(path,'rb') as f,TTFont(f,lazy=True) as tt:
                win=tt['OS/2'].usWinAscent+tt['OS/2'].usWinDescent
                if win>0:ratio=win/tt['head'].unitsPerEm
        except ImportError:raise
        except Exception:pass      # missing, truncated or corrupt font (TTLibError...): Pillow's metrics below, or unmeasurable
        if ratio is None:ratio=sum(_font(font,100).getmetrics())/100
        _CELL_CACHE[path]=ratio
    return _CELL_CACHE[path]

def pillow_size(font,libass_size):
    """Pillow em size drawing as tall as libass `Fontsize=libass_size` (libass makes the font's win ascent+descent equal to Fontsize)."""
    return libass_size/_cell_ratio(font)

def text_width(text,font,libass_size):
    """Pixel width of `text` as libass draws it at `libass_size`; None when the font file or any glyph cannot be measured."""
    try:
        if not _has_glyphs(font,text):return None
        return _font(font,100).getlength(text)*pillow_size(font,libass_size)/100
    except ImportError:raise        # a broken dependency must surface
    except Exception:return None    # font file missing, truncated or corrupt (OSError, fontTools' TTLibError...): no shrink, as before

POP_GROW=1.18   # the active word pops to 112-118 %: lines are fitted as if 118 % wide

def fit_scale(text,font,libass_size,max_width,grow=1.0,floor=50):
    r"""Percent (floor-100, floor 50 unless given) for \fscx\fscy so the text, widened by `grow` (e.g. a pop scale), fits `max_width`; 100 when it fits or cannot be measured."""
    width=text_width(text,font,libass_size)
    if not width or width*grow<=max_width:return 100
    return max(floor,int(max_width*100/(width*grow)))
