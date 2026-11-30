"""Readable opening headings on bright gameplay, blur and facecam layouts."""
import math
import camfx
import frames
import headings
import hype
KEYS=('hook_duration','hook_background','hook_enabled','fade_inout','hook_style')+camfx.KEYS+frames.KEYS+headings.KEYS+hype.STYLE_KEYS
STYLES=headings.OLD_LOOKS+headings.NEW_LOOKS
DEFAULT_STYLE='impact'
def style(body):
    """Look of the opening heading: impact (bold pop, default), neon (glow), banner (colour bar) or box (classic black box), or one of the
    new Pillow-drawn looks (impact2, highlight, outline, gradient, split, glass, bubble, news)."""
    value=body.get('hook_style')
    if value in (None,''):return DEFAULT_STYLE
    if value not in STYLES:raise ValueError('Choose a heading look from the list.')
    return value


STOP=set('the a an and or but for with from that this these those have has had not are was were you your they them their his her its our out into over under what when where which while would could should about because there then than just like very really actually also still more most some any only'.split())


def rounded(w,h,r):
    """ASS drawing of a rectangle with rounded corners (radius r), starting and ending at the top edge."""
    w,h=int(w),int(h);r=int(max(0,min(r,w//2,h//2)))
    if r<2:return f'm 0 0 l {w} 0 l {w} {h} l 0 {h}'
    return (f'm {r} 0 l {w-r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h-r} b {w} {h} {w} {h} {w-r} {h} '
            f'l {r} {h} b 0 {h} 0 {h} 0 {h-r} l 0 {r} b 0 0 0 0 {r} 0')


def keyword(lines):
    """(line, word) of the word to accent: a number first, otherwise the longest meaningful word."""
    best=None
    for i,line in enumerate(lines):
        for j,word in enumerate(line.split()):
            core=''.join(ch for ch in word if ch.isalnum())
            if not core:continue
            score=(100 if any(ch.isdigit() for ch in core) else 0)+(len(core) if core.lower() not in STOP and len(core)>=4 else 0)
            if best is None or score>best[0]:best=(score,i,j)
    return (best[1],best[2]) if best and best[0]>0 else None


def fade_on(body):
    """Optional 0.3 s fade in/out of picture and sound."""
    value=body.get('fade_inout',False)
    if value is None:return False
    if not isinstance(value,bool):raise ValueError('Fade in/out must be on or off.')
    return value
def enabled(body):
    """Opening heading on (default) or off. Off means no heading text, no backing box and no local-model call."""
    value=body.get('hook_enabled',True)
    if value is None:return True
    if not isinstance(value,bool):raise ValueError('Opening heading must be on or off.')
    return value
def settings(body):
    value=body.get('hook_duration',8);duration=float(8 if value in (None,'') else value)
    if not math.isfinite(duration) or not 2<=duration<=60:raise ValueError('Hook duration must be 2–60 seconds.')
    enabled(body);fade_on(body);style(body);camfx.settings(body);frames.settings(body);headings.settings(body);hype.settings(body)
    background=body.get('hook_background',True)
    if not isinstance(background,bool):raise ValueError('Hook background must be on or off.')
    return duration,background

def events(lines,width,height,y,scale,body,drawable=None,emoji=False):
    """ASS background + text, separate layers; no alteration of the source footage. `drawable` (new looks): whether Pillow can draw the
    whole cleaned heading, as styling.Plan decides; None tests the wrapped lines. `emoji`: the caller overlays the heading's emoji in
    colour (sprites()), so they are left out of the text here, their room kept."""
    from captions import BS,stamp,safe
    if not enabled(body):return []
    duration,background=settings(body)
    look=style(body)
    if look in headings.NEW_LOOKS and (headings.drawable(' '.join(lines)) if drawable is None else drawable):return []  # styling.Plan overlays the Pillow-drawn heading
    if look in headings.NEW_LOOKS:look=headings.FALLBACK[look]
    marked=emoji_marks(lines,width,_frame(lines,width,height,y,scale,look)[1],_frame(lines,width,height,y,scale,look)[0]) if emoji else None
    if look!='box':return _styled(lines,width,height,y,scale,duration,look,BS,stamp,safe,marked[0] if marked else None)
    size=round((78 if len(lines)==1 else 72 if len(lines)==2 else 66)*scale)
    pad=max(8,round(26*scale));line_height=round(size*1.22)
    box_w=min(round(width*.94),round(max(len(line) for line in lines)*size*.67)+pad*2)
    box_h=line_height*len(lines)+pad*2
    x=(width-box_w)//2;y=max(pad,min(round(y),height-box_h-pad));end=stamp(duration,True)
    result=[]
    if background:
        shape=rounded(box_w,box_h,round(24*scale))
        tags='{'+BS+f'an7{BS}pos({x},{y}){BS}bord0{BS}shad0{BS}1c&H000000&{BS}1a&H20&{BS}p1'+'}'
        result.append(f'Dialogue: 2,0:00:00.00,{end},Main,,0,0,0,,{tags}{shape}')
    text=(BS+'N').join(marked[0] if marked else [safe(line).upper() for line in lines])
    tags='{'+BS+f'an8{BS}pos({width//2},{y+pad}){BS}fs{size}{BS}b1{BS}c&H00FFFFFF&{BS}3c&H00000000&{BS}bord2{BS}shad0{BS}fad(120,180)'+'}'
    result.append(f'Dialogue: 3,0:00:00.00,{end},Main,,0,0,0,,{tags}{text}')
    return result

def _styled(lines,width,height,y,scale,duration,look,BS,stamp,safe,texts=None):
    """Impact / neon / banner headings: big bold text, one accent word, pop-in, optional glow or colour bar."""
    PINK,CYAN,LIME,YELLOW,WHITE,BLACK='&H00A54BFF&','&H00F7E858&','&H0058FBD4&','&H0000E5FF&','&H00FFFFFF&','&H00000000&'
    accent={'impact':YELLOW,'neon':LIME,'banner':LIME}[look]
    size=round(({1:100,2:92}.get(len(lines),80))*scale)
    line_h=round(size*1.14);pad=max(8,round(24*scale))
    key=keyword(lines)
    rows=[]
    for i,line in enumerate(lines):
        words=(texts[i] if texts else safe(line).upper()).split()
        if key and key[0]==i and key[1]<len(words):
            words[key[1]]='{'+BS+'1c'+accent+'}'+words[key[1]]+'{'+BS+'1c'+WHITE+'}'
        rows.append(' '.join(words))
    text=(BS+'N').join(rows)
    longest=max(len(line) for line in lines)
    box_h=line_h*len(lines)
    y_top=max(pad,min(round(y),height-box_h-pad*4))
    end=stamp(duration,True);x=width//2;out=[]
    pop=BS+'fscx125'+BS+'fscy125'+BS+'t(0,150,'+BS+'fscx100'+BS+'fscy100)'
    if look=='banner':
        bar_h=box_h+pad*2;inset=pad*2;bar_w=width-inset*2
        out.append(f'Dialogue: 2,0:00:00.00,{end},Main,,0,0,0,,'+'{'+BS+f'an7{BS}pos({inset},{y_top-pad}){BS}bord0{BS}shad0{BS}1c{PINK}{BS}1a&H18&{BS}fad(60,180){BS}p1'+'}'+rounded(bar_w,bar_h,round(34*scale)))
    if look=='neon':
        glow=BS+'1a&HFF&'+BS+'3c'+PINK+BS+f'bord{round(14*scale)}{BS}blur{round(16*scale)}'
        out.append(f'Dialogue: 2,0:00:00.00,{end},Main,,0,0,0,,'+'{'+BS+f'an8{BS}pos({x},{y_top}){BS}fs{size}{BS}b1'+glow+BS+'fad(60,180)'+'}'+text)
    outline=({'impact':BLACK,'neon':CYAN,'banner':BLACK})[look]
    bord=round(({'impact':8,'neon':3,'banner':6})[look]*scale)
    shadow=round(4*scale) if look!='neon' else 0
    main='{'+BS+f'an8{BS}pos({x},{y_top}){BS}fs{size}{BS}b1{BS}1c{WHITE}{BS}3c{outline}{BS}bord{bord}{BS}shad{shadow}{BS}4c&H80000000&'+pop+BS+'fad(60,180)'+'}'+text
    out.append(f'Dialogue: 3,0:00:00.00,{end},Main,,0,0,0,,'+main)
    if look=='impact':
        bw=round(min(width*.5,max(160*scale,longest*size*.33)));bh=max(6,round(10*scale))
        by=y_top+box_h+round(8*scale);bx=(width-bw)//2
        out.append(f'Dialogue: 2,0:00:00.00,{end},Main,,0,0,0,,'+'{'+BS+f'an7{BS}pos({bx},{by}){BS}bord0{BS}shad0{BS}1c{PINK}{BS}fad(60,180){BS}p1'+'}'+rounded(bw,bh,bh//2))
    return out


# ---- colour emoji in the subtitle-drawn headings. libass draws an emoji as a one-colour outline, so for an export the emoji is
# taken out of the heading text (hard spaces keep its room) and drawn over it as a colour picture (sprites()).
import re
_EMO='[\U0001F000-\U0001FAFF☀-➿⬀-⯿←-⏿]'
EMOJI_RX=re.compile(_EMO+'(?:️|[\U0001F3FB-\U0001F3FF])?(?:‍'+_EMO+'️?)*')
EMOJI_SIZE=.72       # the emoji's larger side, times the heading's libass font size (a little taller than the capitals)

def _frame(lines,width,height,y,scale,look):
    """(size, top): the \fs size events() writes for this old look and the y of the first text line's top, as events() places it."""
    n=len(lines)
    if look=='box':
        size=round((78 if n==1 else 72 if n==2 else 66)*scale);pad=max(8,round(26*scale));box_h=round(size*1.22)*n+pad*2
        return size,max(pad,min(round(y),height-box_h-pad))+pad
    size=round(({1:100,2:92}.get(n,80))*scale);pad=max(8,round(24*scale))
    return size,max(pad,min(round(y),height-round(size*1.14)*n-pad*4))

def emoji_marks(lines,width,top,size):
    """For heading lines drawn centred at width/2 from `top` down at \fs `size` (before the Hook font's scale): (texts, marks).
    `texts` are the lines upper-cased with every emoji replaced by hard spaces, `marks` [(emoji, centre x, centre y, px)] where
    each one goes. None when there is no emoji, no emoji font, or the line cannot be measured (the text then stays as it is)."""
    import caption_look
    from captions import HOOK_FONT,FONT_SCALE,BS,safe
    rows=[safe(line).upper() for line in lines]
    if not any(EMOJI_RX.search(r) for r in rows) or not frames.EMOJI.exists():return None
    real=round(size*FONT_SCALE[HOOK_FONT])      # captions.write scales the heading's \fs by the Hook font's factor
    space=caption_look.text_width(' ',HOOK_FONT,real)
    if not space:return None
    px=max(8,round(real*EMOJI_SIZE));n=max(1,math.ceil(px*1.1/space))
    texts,marks=[],[]
    for i,row in enumerate(rows):
        plain=EMOJI_RX.sub(' '*n,row)
        total=caption_look.text_width(plain,HOOK_FONT,real) if plain.strip() else n*space*len(EMOJI_RX.findall(row))
        if total is None:return None
        for m in EMOJI_RX.finditer(row):
            before=EMOJI_RX.sub(' '*n,row[:m.start()])
            left=caption_look.text_width(before,HOOK_FONT,real) if before else 0
            if left is None:return None
            marks.append((m.group(0),width/2-total/2+left+n*space/2,top+(i+.5)*real,px))
        texts.append(EMOJI_RX.sub(lambda m:(BS+'h')*n,row))
    return texts,marks

def sprites(hook,width,height,y,body,data):
    """The colour emoji of the heading an export draws with events(..., emoji=True): [(png path, x, y, seconds)] to overlay
    after the subtitles from 0 s for `seconds`. [] when the heading is off, has no emoji, or is drawn by Pillow (new looks)."""
    import hashlib
    from pathlib import Path
    import captions,hype_fx
    hook=str(hook or '')
    if not hook.strip() or not enabled(body):return []
    look=style(body)
    if look in headings.NEW_LOOKS:
        if headings.drawable(headings.clean(hook)):return []
        look=headings.FALLBACK[look]
    scale=min(width/1080,height/1920)
    lines=captions.hook_lines(hook,width=max(12,int(width/(82*scale*.6))))
    size,top=_frame(lines,width,height,y,scale,look)
    found=emoji_marks(lines,width,top,size)
    if not found:return []
    folder=Path(data)/'heading_cache';out=[]
    for emoji,cx,cy,px in found[1]:
        glyph=hype_fx._glyph(emoji,px)
        if glyph is None:continue
        path=folder/('emo'+hashlib.sha1(f'{emoji}|{px}'.encode('utf-8')).hexdigest()[:16]+'.png')
        if not path.is_file():
            folder.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix('.part.png');glyph.convert('RGBA').save(tmp,'PNG');tmp.replace(path)
        out.append((str(path),round(cx-glyph.width/2),round(cy-glyph.height/2),settings(body)[0]))
    return out

def attach(app):
    from fastapi import HTTPException
    @app.post('/hooks/suggest')
    def suggest(body:dict):
        import smart,curation
        text=str(body.get('text','')).strip()
        if not 15<=len(text)<=30000:raise HTTPException(400,'Generate or import subtitles for the selected clip first.')
        model=smart._model(True)
        if not model:return {'hook':curation.extract_hook(text),'model':None,'evidence':'Extracted from the supplied transcript'}
        try:return {'hook':smart._heading(model,text),'model':model}
        except Exception as error:raise HTTPException(503,'The AI model failed. '+str(error)[-160:])
