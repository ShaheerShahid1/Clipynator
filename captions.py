"""Independent word-timed ASR, editable transcript and styled ASS/SRT."""
from pathlib import Path
from translit import to_hinglish
import caption_look
import json,math,os,re,threading,subprocess
MODELS={}
ROMAN_PROMPT='Aaj hum GTA 6 ke baare mein baat karenge, yeh bahut mast hai. Kya haal hai bhai, chalo shuru karte hain. Matlab ekdum sahi hai, nahi yaar, bilkul.'
DEVA_PROMPT='यह हिंदी और अंग्रेज़ी में गेमिंग वीडियो है। GTA, गेमप्ले, क्लिपिंग, वीडियो, टूल।'

def large_v3():
    snaps=list((Path.home()/'.cache/huggingface/hub/models--Systran--faster-whisper-large-v3/snapshots').glob('*'))
    return str(snaps[0]) if snaps else 'large-v3'

def _best_hindi():
    """large-v3 is clearly better at Hindi than distilled turbo, but on a 6 GB GPU shared with other apps it measured
    ~6 minutes for a 40 s clip (memory spill). Auto-use it only when 3.4 GB of GPU memory is really free."""
    try:
        if os.environ.get('NEONCLIPPING_CPU')=='1':return ''
        free=int(subprocess.run(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5).stdout.split()[0])
        if free>=3400:return large_v3()
    except Exception:pass
    return ''

def _load(WhisperModel,spec,data):
    """GPU first (int8_float16, ~10x faster than CPU), CPU int8 as fallback. Never crashes on a missing CUDA runtime."""
    import sys
    site=Path(sys.prefix)/'Lib'/'site-packages'/'nvidia'
    for sub in ('cublas','cudnn'):
        b=site/sub/'bin'
        if b.exists():
            try:os.add_dll_directory(str(b))
            except (OSError,AttributeError):pass
            os.environ['PATH']=str(b)+os.pathsep+os.environ['PATH']
    big=('large-v3' in spec) and ('turbo' not in spec)
    if big:                       # large-v3 spilling out of a full 6 GB GPU measured 384 s vs 87 s on the CPU for a 30 s clip
        try:
            free=int(subprocess.run(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5).stdout.split()[0])
        except Exception:free=0
        big=free<3400
    try:                          # no NVIDIA/CUDA here (a Mac, a laptop without a GPU): skip the doomed GPU attempt
        import ctranslate2;has_cuda=ctranslate2.get_cuda_device_count()>0
    except Exception:has_cuda=True   # cannot tell: keep the old behaviour (try the GPU, fall back to CPU)
    if os.environ.get('NEONCLIPPING_CPU')!='1' and not big and has_cuda:
        try:
            m=WhisperModel(spec,device='cuda',compute_type='int8_float16',download_root=str(data/'models'))
            list(m.transcribe(__import__('numpy').zeros(16000,dtype='float32'))[0])   # prove cuDNN/cuBLAS really load
            return m
        except Exception:pass
    return WhisperModel(spec,device='cpu',compute_type='int8',cpu_threads=max(1,(os.cpu_count() or 4)-2),download_root=str(data/'models'))
def ascii_fold(text):
    """Hinglish is written in plain English letters: fold accents (nosga, funcao) and drop stray non-Latin symbols Whisper hallucinates."""
    import unicodedata
    folded=''.join(c for c in unicodedata.normalize('NFKD',text) if not unicodedata.combining(c))
    return ''.join(c for c in folded if ord(c)<128 or c in '’‘“”…।')

def collapse_repeats(words,limit=3):
    """Whisper sometimes loops on noisy audio ("chal chal chal chal chal ..."). A word said more than `limit` times in a row is cut back to `limit`
    (Hindi really does say "bhaag bhaag bhaag", so three in a row stay)."""
    out=[];run=0;prev=None
    for w in words:
        key=w['text'].lower().strip('.,!?;:')
        run=run+1 if key==prev else 1
        prev=key
        if key and run>limit:continue
        out.append(w)
    return out

TURBO_FILES=('model.bin','config.json','tokenizer.json','vocabulary.json')
def internet_ok(host='huggingface.co',timeout=4):
    import socket
    try:
        socket.create_connection((host,443),timeout=timeout).close()
        return True
    except OSError:
        return False


def _turbo_spec():
    """Path of a COMPLETE large-v3-turbo snapshot. A half-finished download (only model.bin) used to fail every job with
    "Cannot load the vocabulary from the model directory", so an incomplete one is repaired (missing small files only)."""
    repo='mobiuslabsgmbh/faster-whisper-large-v3-turbo'
    snaps=Path.home()/('.cache/huggingface/hub/models--'+repo.replace('/','--')+'/snapshots')
    def complete():
        return [p for p in snaps.glob('*') if all((p/f).exists() for f in TURBO_FILES)]
    ok=complete()
    if not ok:
        if not internet_ok():
            raise RuntimeError('The speech model is not downloaded yet and huggingface.co cannot be reached. Connect to the internet once so it can download (about 1.6 GB), or use YouTube captions.')
        try:
            from huggingface_hub import snapshot_download
            snapshot_download(repo)
            ok=complete()
        except Exception:pass
    return str(ok[0]) if ok else 'small'

LOCK=threading.Lock()

def _load_audio(path):
    """16 kHz mono WAV written by ffmpeg -> float32 numbers, so faster-whisper never has to open the file with PyAV."""
    import wave, numpy as np
    with wave.open(str(path), 'rb') as w:
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def audio_cut(start,end):
    """FFmpeg arguments that put the audio of start..end on a timeline starting at 0, without losing the beginning.
    A plain `-ss start` before the input jumps to a video keyframe: in a live clip the picture starts ~0.7 s after the sound,
    so `-ss 0` silently dropped that first 0.7 s of audio and every caption came that much too early. Seek near the
    point first (fast), then trim exactly while decoding; from the very start, do not seek at all.
    Returns (arguments before -i, arguments after -i)."""
    start=max(0.0,float(start));length=f'{max(0.0,float(end)-start):.3f}'
    if start<15:return [],(['-ss',f'{start:.3f}'] if start else [])+['-t',length]      # near the start: decode from 0, trim exactly
    coarse=start-10
    return ['-ss',f'{coarse:.3f}'],['-ss',f'{start-coarse:.3f}','-t',length]
def transcribe(source,start,end,data,report=lambda message:None,language=None,model=None):
    report('Loading local speech model (first use may download it)')
    from faster_whisper import WhisperModel
    spec=model or os.environ.get('FACECAM_ASR_MODEL','') or (_best_hindi() if language in ('hi','hinglish') else '')
    if not spec:
        spec=_turbo_spec()
    model_tag=Path(spec).name[:14]
    key=f'{source.stem}-{start:.2f}-{end:.2f}-{language or "auto"}-{model_tag}-v4'      # v4: audio no longer cut short at the start (see audio_cut)
    cached=data/(key+'.words.json')
    if cached.exists():return json.loads(cached.read_text(encoding='utf-8'))
    with LOCK:
        MODEL=MODELS.get(spec)
        if MODEL is None:
            MODEL=MODELS[spec]=_load(WhisperModel,spec,data)
        audio=data/(key+'.wav')
        before,after=audio_cut(start,end)
        subprocess.run(['ffmpeg','-y','-v','error',*before,'-i',str(source),*after,'-vn','-ac','1','-ar','16000',str(audio)],capture_output=True,check=True,timeout=300)
        try:
            report('Transcribing selected clip locally')
            # 'hinglish' = Hindi speech written in Roman letters (a Roman-script prompt steers Whisper to it)
            prompt=DEVA_PROMPT if language in ('hi','hinglish') else None
            segments,info=MODEL.transcribe(_load_audio(audio),beam_size=5,language=('hi' if language=='hinglish' else language) or None,initial_prompt=prompt,word_timestamps=True,vad_filter=True,condition_on_previous_text=False)
            words=[]
            for segment in segments:
                report(f'speech {int(segment.end)}/{int(end-start)} s')
                for w in segment.words or []:
                    text=w.word.strip()
                    if language=='hinglish':text=ascii_fold(to_hinglish(text)).strip()
                    if text and w.end>w.start:words.append({'start':round(max(0,w.start),3),'end':round(min(end-start,w.end),3),'text':text})
            words=collapse_repeats(words)
            result={'words':words,'language':info.language,'duration':end-start,'model':model_tag}
            cached.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8');return result
        finally:audio.unlink(missing_ok=True)

def stamp(t,ass=False):
    units=int(round(max(0,float(t))*(100 if ass else 1000)));h,units=divmod(units,(360000 if ass else 3600000));m,units=divmod(units,(6000 if ass else 60000));s,u=divmod(units,(100 if ass else 1000))
    return f'{h}:{m:02}:{s:02}.{u:02}' if ass else f'{h:02}:{m:02}:{s:02},{u:03}'

# style -> (rest colour, active colour, outline/shadow tags, font size, pop scale %). ASS colours are BGR.
STYLES={
 'gta':('&H00EFFF43&','&H00A845FF&',r'\bord4\3c&H00560C31&\shad5\4c&H00FFCC00&\blur0.7',84,0),   # 84 (was 72): Bangers is narrow, 72 read small next to the others
 'bold':('&H00FFFFFF&','&H003DF3CB&',r'\bord6\shad4',72,0),
 'hormozi':('&H00FFFFFF&','&H00FFFF00&',r'\bord7\3c&H00000000&\shad4\4c&H80000000&',84,112),
 'mrbeast':('&H0000FFFF&','&H000066FF&',r'\bord9\3c&H00000000&\shad5\4c&H00000000&',90,112),
}
STYLES.update({
 'karaoke':('&H00FFFFFF&','&H0000E5FF&',r'\bord8\3c&H00000000&\shad3\4c&H80000000&',84,110),          # white line, yellow word being spoken
 'tiktok':('&H00FFFFFF&','&H0058FBD4&',r'\bord5\3c&H00000000&\shad2\4c&H80000000&',70,0),            # classic TikTok: mixed case, black stroke, lime word
 'pill':('&H00FFFFFF&','&H00000000&',r'\bord4\3c&H00000000&\shad0',74,0),                           # the spoken word sits on a lime pill
 'oneword':('&H0000E5FF&','&H0000E5FF&',r'\bord9\3c&H00000000&\shad4\4c&H80000000&',118,116),       # one huge word at a time
 'cine':('&H00F2F2F2&','&H00FFFFFF&',r'\bord2\3c&H00101010&\shad2\4c&H80000000&\fsp3\blur0.6',54,0),  # quiet cinematic lowercase
 'boxed':('&H00FFFFFF&','&H0000E5FF&',r'\3c&H00181018&\3a&H30&\shad0',64,0),                        # dark box behind the line
 'outlined':('&H00FFFFFF&','&H00FFFFFF&',r'\bord8\3c&H00000000&\shad0',76,108),                     # white with a thick black outline
 'comic':('&H0000E5FF&','&H00FFFFFF&',r'\bord10\3c&H00000000&\shad6\4c&H00A54BFF&\i1',88,112),      # yellow comic with a pink shadow
 'softneon':('&H00FFFBE9&','&H00FFF339&',r'\bord2\3c&H00442A0A&\shad0',76,0),                      # light cyan glow
 'hype':('&H00FFFFFF&','&H00FF66B2&',r'\bord6\3c&H00000000&\shad0',84,0),                            # white line + coloured keyword line, glow
})
HYPE_ACCENTS=('#39FF14','#FFE600','#39FF14','#FF4FD8','#39FF14','#FF3B3B')     # the Hype keyword line, by group index: mostly green, yellow, pink, red
STYLE_FLAGS={
 'tiktok':{'mixed':True},
 'pill':{'mixed':True,'active_tags':r'\1c&H00000000&\3c&H0058FBD4&\bord16\shad0','rest_tags':r'\1c&H00FFFFFF&\3c&H00000000&\bord4\shad0'},
 'oneword':{'max_words':1,'anim':'one_by_one'},
 'cine':{'lower':True},
 'boxed':{'mixed':True,'style':'Boxed'},
 'outlined':{'mixed':True},
 'hype':{'hype':True},
}
DEFAULT_STYLE='karaoke'
DEFAULT_WORDS=3   # words per caption line (was 4): bigger, faster lines read better on Shorts
STYLE_NAMES=tuple(STYLES)+('clean',)

# Bundled Shorts fonts (fonts/, SIL OFL / Apache, licences in fonts/licenses). Every style used to fall back to Arial.
STYLE_FONTS={'gta':'Bangers','bold':'Montserrat Black','hormozi':'Montserrat Black','mrbeast':'Luckiest Guy','karaoke':'Poppins Black',
 'tiktok':'Poppins ExtraBold','pill':'Poppins ExtraBold','oneword':'Anton','cine':'Poppins SemiBold','boxed':'Poppins ExtraBold',
 'outlined':'Archivo Black','comic':'Bangers','clean':'Poppins SemiBold','softneon':'Poppins ExtraBold',
 'hype':'Poppins Black'}
# libass sizes a font by its ascent+descent, and these faces have tall metrics, so at the same size they render much smaller than
# the Arial the style sizes were tuned on. Measured "WAIT GRASS" at size 100: scale = min(Arial cap height / font's, Arial width / font's),
# i.e. as big as Arial but never wider, so the line-wrap estimate (tuned on Arial) still keeps lines on screen.
FONT_SCALE={'Montserrat Black':1.28,'Montserrat ExtraBold':1.30,'Poppins Black':1.57,'Poppins ExtraBold':1.59,'Poppins SemiBold':1.62,
 'Anton':1.33,'Bebas Neue':1.18,'Bangers':1.51,'Luckiest Guy':1.10,'Archivo Black':1.09}
BUNDLED_FONTS=tuple(FONT_SCALE)
HOOK_FONT='Montserrat Black'
FONTS_SRC=Path(__file__).resolve().parent/'fonts'

def fontsdir(data):
    """':fontsdir=fonts' for FFmpeg's ass filter, run with cwd=data. The fonts are copied next to the data so the path is always
    relative (an absolute Windows path needs drive-letter escaping inside a filtergraph, and the data folder can be on another drive)."""
    import shutil
    dest=Path(data)/'fonts'
    try:
        dest.mkdir(exist_ok=True)
        for f in FONTS_SRC.glob('*.ttf'):
            t=dest/f.name
            if not t.exists() or t.stat().st_size!=f.stat().st_size:shutil.copy2(f,t)
    except OSError:return ''
    return ':fontsdir=fonts'

def safe(text):return str(text).replace('\\','/').replace('{','(').replace('}',')').replace('\n',' ')

# ---- star-censoring (caption_star): a swear keeps its first letter and loses its first vowel, SH*T, F*CK
_SWEAR_ROOTS=('fuck','shit','bitch','damn','ass','asshole','bastard','dick','crap','piss','cunt','motherfucker','bullshit','goddamn','dumbass','wtf',
              'chutiya','bhenchod','madarchod','gandu','bsdk')      # not 'bc' / 'mc': MC (Minecraft, an MC) and BC are everyday words
SWEARS=frozenset(root+end for root in _SWEAR_ROOTS+('motherfuck',) for end in ('','s','es','ed','er','ers','ing','in','y'))
_STAR_FROM={'motherf':7}      # compound swears starred in their swear part: motherf*cking, not m*therfucking

def _star_part(part):
    """One hyphen-free piece of a word, starred in place when its letters/digits (apostrophes and other marks left out), or the
    letters before its first mark ("shit" in "shit's"), are a swear."""
    pos=[i for i,ch in enumerate(part) if ch.isalnum()]
    if len(pos)<2:return part
    lead=0
    while lead<len(pos) and pos[lead]==pos[0]+lead:lead+=1      # the letters before the first mark inside the word
    for n in (len(pos),lead):
        core=''.join(part[i] for i in pos[:n]).lower()
        if n<2 or core not in SWEARS:continue
        start=next((v for k,v in _STAR_FROM.items() if core.startswith(k)),1)
        at=next((x for x in range(start,n-1) if core[x] in 'aeiou'),start if start<n else 1)
        return part[:pos[at]]+'*'+part[pos[at]+1:]
    return part

def star(text):
    """`text` with each swear (SWEARS, matched on its lower-case letters/digits) starred at its first vowel after the first letter
    (else its second letter), each hyphen part on its own; punctuation and letter case are kept: 'SHIT!' -> 'SH*T!',
    "shit's" -> "sh*t's", 'holy-shit' -> 'holy-sh*t', 'ass' -> 'a*s'."""
    return re.sub(r'\S+',lambda m:'-'.join(_star_part(p) for p in m.group(0).split('-')),str(text))

PAUSE=0.6     # a silence this long always starts a new line: a word not yet spoken must not show next to one already said

def group_words(words,max_words=4,max_chars=24,gap=0.45):
    """2-4 word caption groups that follow the speech: break after punctuation or a pause, never mid-phrase padding.
    After a clear pause (PAUSE) the next word starts a new line even if the current one has a single word."""
    groups=[];cur=[]
    for i,w in enumerate(words):
        cur.append(w)
        nxt=words[i+1] if i+1<len(words) else None
        text=w['text'].rstrip()
        chars=sum(len(x['text'])+1 for x in cur)
        stop=nxt is None or len(cur)>=max_words or nxt['start']-w['end']>=PAUSE or (len(cur)>=2 and (text[-1:] in '.?!,;:।…' or nxt['start']-w['end']>gap)) or (len(cur)>=2 and chars+len(nxt['text'])>max_chars)
        if stop:groups.append(cur);cur=[]
    # a lone trailing word reads badly: merge it into the previous group when that stays <=4 words
    if len(groups)>1 and len(groups[-1])==1 and len(groups[-2])<max_words and groups[-1][0]['start']-groups[-2][-1]['end']<gap:
        lone=groups.pop();groups[-1]+=lone       # (groups[-2]+=groups.pop() stored into the wrong group after the pop)
    if max_words>1 and len(groups)>1 and len(groups[-1])==1 and len(groups[-2])>=max_words and groups[-1][0]['start']-groups[-2][-1]['end']<PAUSE:     # 4+1 -> 3+2
        groups[-1].insert(0,groups[-2].pop())
    return groups

def hook_lines(hook,width=17,max_lines=3):
    """Whole words only, 1-3 short centred lines (the old fixed-position hook ran off both screen edges)."""
    import textwrap
    words=safe(hook).split()
    text=' '.join(words)
    if len(text)>60:
        text=text[:60].rsplit(' ',1)[0]
    lines=textwrap.wrap(text,width=width) or ['']
    return lines[:max_lines]

BS=chr(92)
ANIMS=('highlight','pop_in','pop_in_line','one_by_one','build_up','full_line')

# ---- editor preview: the same groups, colours, font, size and outline write() burns in, as plain values the browser can draw.
# The editor used to guess each style in CSS and drifted from the export (other colours, Impact instead of Montserrat, fixed size).
# libass sizes a font by its full line height, CSS by the em: cap height at libass size 100 (measured from real renders, bold Arial
# as the styles use it) against the font's own cap height per em converts one to the other.
LIBASS_CAP100={'Arial':65,'Montserrat Black':46,'Montserrat ExtraBold':46,'Poppins Black':40,'Poppins ExtraBold':40,'Poppins SemiBold':40,
               'Anton':49,'Bebas Neue':55,'Bangers':43,'Luckiest Guy':59,'Archivo Black':52}
_CSS_CAP={}

def _css_cap(font):
    """Cap height per em of `font` (what CSS sizes by); 0.72 when the font file is not found."""
    if font not in _CSS_CAP:
        ratio=.72
        try:
            from PIL import ImageFont
            files={}
            for f in FONTS_SRC.glob('*.ttf'):
                fam,sty=ImageFont.truetype(str(f),20).getname();files[fam if sty=='Regular' else f'{fam} {sty}']=f
            path=files.get(font) or (Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arialbd.ttf' if font=='Arial' else None)
            if path:
                box=ImageFont.truetype(str(path),1000).getbbox('H');ratio=(box[3]-box[1])/1000
        except (OSError,ImportError,ValueError):pass
        _CSS_CAP[font]=ratio
    return _CSS_CAP[font]

def _hex(ass_colour):
    """'&H00BBGGRR&' (alpha first, 00 = solid) -> ('#RRGGBB', opacity)."""
    m=re.search(r'&H([0-9A-Fa-f]{2})?([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})',str(ass_colour))
    if not m:return '#000000',1.0
    a,b,g,r=m.groups();return '#'+r+g+b,round(1-int(a or '00',16)/255,2)

def _last(tags,name,default=None):
    found=re.findall(BS+BS+name+r'(&H[0-9A-Fa-f]+&|[\d.]+)',tags)
    return found[-1] if found else default

def _fit(group_text,font,size,appearance,width,pop,anim='highlight',two=1):
    """Shrink percent (100 = untouched) that keeps a caption group inside the safe width; group_text is the list of cased words. Shared by write() and preview()."""
    look=appearance or {}
    try:cw=float(look['caption_width']) if 60<=float(look.get('caption_width') or 0)<=92 else None
    except (TypeError,ValueError):cw=None
    safe_px=cw/100*width if cw else width-100*width/1080
    grow=caption_look.POP_GROW if (bool(pop) or anim in ('pop_in','one_by_one') or look.get('caption_hl')=='scale') else 1.0
    brk=_break(list(group_text)) if two>1 else None
    if brk:return min(caption_look.fit_scale(' '.join(group_text[:brk]),font,size,safe_px,grow,floor=25),
                      caption_look.fit_scale(' '.join(group_text[brk:]),font,size,safe_px,grow,floor=25))
    return caption_look.fit_scale(' '.join(group_text),font,size,safe_px,grow,floor=25)

def preview(words,style,anim='highlight',appearance=None,position=1450):
    """What write() would draw for these words, for the editor: sizes in pixels of a 1080x1920 frame."""
    from brands import appearance as validate_appearance,ass_color
    custom=validate_appearance(appearance or {})
    flags=STYLE_FLAGS.get(style,{})
    if flags.get('anim') and anim=='highlight':anim=flags['anim']
    rest,active,extra,size,_pop=(('&H00FFFFFF&','&H00FFFFFF&',BS+'bord3',58,0) if style=='clean' else STYLES[style])
    rest=ass_color(custom['caption_color']) if 'caption_color' in custom else rest
    active=ass_color(custom['caption_active']) if 'caption_active' in custom else active
    if 'caption_outline' in custom:extra+=BS+'3c'+ass_color(custom['caption_outline'])
    font=custom.get('caption_font') or STYLE_FONTS.get(style,'Arial')
    libass_size=custom.get('caption_size',size)*FONT_SCALE.get(font,1)
    font_size=custom.get('caption_size',STYLES.get(style,('','','',58,0))[3])
    try:nk=caption_look.validate(appearance or {})
    except ValueError:nk={}
    two=2 if nk.get('caption_lines')==2 else 1
    if 'caption_reveal' in nk:anim='build_up' if nk['caption_reveal']=='spoken' else 'highlight'
    star_on=(appearance or {}).get('caption_star') is True
    if star_on:words=[{**w,'text':star(w['text'])} for w in words]
    groups=group_words(words,max_words=(flags.get('max_words') or custom.get('caption_max_words',DEFAULT_WORDS))*two,max_chars=int((1080-100)/(font_size*0.62))*two)
    index={id(w):i for i,w in enumerate(words)}
    boxed=flags.get('style')=='Boxed'
    outline=_hex(_last(extra,'3c','&H00100B18&'))
    shadow=_hex(_last(extra,'4c','&H99000000&'))
    pill=_hex(_last(flags.get('active_tags',''),'3c','')) if style=='pill' else None
    cap=LIBASS_CAP100.get(font)
    css_size=libass_size*cap/100/_css_cap(font) if cap else libass_size*.8      # a system font nobody measured: close enough
    case='lower' if (style=='clean' or flags.get('lower')) else 'mixed' if flags.get('mixed') else 'upper'
    if 'caption_case' in nk:case={'upper':'upper','lower':'lower','normal':'mixed'}[nk['caption_case']]
    cs={'upper':lambda v:v.upper(),'lower':lambda v:v.lower(),'mixed':lambda v:v}[case]
    fsize=round(custom.get('caption_size',size)*FONT_SCALE.get(font,1))
    scales=[_fit([cs(safe(w['text'])) for w in g],font,fsize,appearance,1080,_pop,anim,two) for g in groups if g]
    # one_by_one: write() fits each word on its own, so the editor scales each word by its own number
    word_scales=[[_fit([cs(safe(w['text']))],font,fsize,appearance,1080,_pop,anim,two) for w in g] for g in groups if g] if anim=='one_by_one' else None
    try:cw=float((appearance or {}).get('caption_width'));cw=cw if 60<=cw<=92 else None
    except (TypeError,ValueError):cw=None
    safe_width=round(cw/100*1080) if cw else 980
    soft_default=nk.get('caption_shadow') or 'style'
    extras={}
    if flags.get('hype'):extras['hype']={'accents':list(HYPE_ACCENTS),'glow':True}
    if star_on:extras['starred']={str(i):w['text'] for i,w in enumerate(words) if '*' in w['text']}      # word index -> the starred text the export burns in
    return {**extras,'font':font,'bold':font not in BUNDLED_FONTS,'size':round(css_size,1),
            'rest':_hex(rest)[0],'active':_hex(active)[0],
            'outline':0 if boxed else float(_last(extra,'bord',5)),'outline_color':outline[0],
            'shadow':0 if boxed else float(_last(extra,'shad',2)),'shadow_color':shadow[0],'shadow_opacity':shadow[1],
            'case':case,
            'highlight':not ((anim=='full_line' or (style=='clean' and anim=='highlight' and 'caption_active' not in custom)) and 'caption_reveal' not in nk),
            'boxed':_hex(_last(extra,'3c','&H00181018&'))[0] if boxed else None,
            'pill':pill[0] if pill else None,'pill_text':_hex(_last(flags.get('active_tags',''),'1c',''))[0] if pill else None,
            'y':position,'groups':[[index[id(w)] for w in g] for g in groups if g],'scale':scales,'word_scale':word_scales,'safe_width':safe_width,
            'outline_w':nk.get('caption_outline_w',float(_last(extra,'bord',5))),'shadow_mode':soft_default,'shadow_d':nk.get('caption_shadow_d',4),
            'bg':nk.get('caption_bg','none'),'bg_color':nk.get('caption_bg_c','#000000'),'bg_alpha':nk.get('caption_bg_a',caption_look.BG_ALPHA),
            'hl':nk.get('caption_hl','color'),'anim_in':nk.get('caption_in','style'),'reveal':nk.get('caption_reveal','spoken' if anim in ('build_up','pop_in','one_by_one') else 'line'),'lines':two,
            # for the editor's motion and box sizes: libass line height (px of 1080 wide), the font's size factor (a set outline
            # width is multiplied by it), the style's own pop % (0 = none) and the caption animation in effect
            'em':fsize,'font_scale':FONT_SCALE.get(font,1),'pop':int(_pop or 0),'anim':anim}

def _break(cased):
    """Index of the word that starts line 2: the word boundary nearest the middle (by characters); None for a single word."""
    if len(cased)<2:return None
    total=len(' '.join(cased));best=None
    for i in range(1,len(cased)):
        left=len(' '.join(cased[:i]));gap=abs(left-(total-left-1))
        if best is None or gap<best[0]:best=(gap,i)
    return best[1]

def _opacity_hex(percent):
    """Opacity percent (100 = solid) as an ASS alpha value, '&H33&' for 80 %."""
    return '&H%02X&'%max(0,min(255,round((100-percent)*2.55)))

def _fancy(group,begin,end,cased,brk,nk,font,size,fit,sc,width,position,extra,rest,active,at,rt,pop,anim,ev_style,punch,scale,full,word_fit=None):
    """Dialogue lines of one caption group for the new look options that need more than tags on the old events: two lines,
    backgrounds and highlights drawn as Layer 0 shapes, soft shadow copies and per-word or whole-line entrance motion."""
    import hooks
    from brands import ass_color
    hl=nk.get('caption_hl','color');inn=nk.get('caption_in');keep_space=nk.get('caption_reveal')=='spoken';bg=nk.get('caption_bg','none')
    soft=nk.get('caption_shadow')=='soft';sd=round(nk.get('caption_shadow_d',4)*scale)
    style_at,style_rt=at,rt      # the colour highlight's own tags, for a pill line that cannot be measured
    if hl!='color':at=rt=''
    bgc=ass_color(nk.get('caption_bg_c','#000000'));bga=_opacity_hex(nk.get('caption_bg_a',caption_look.BG_ALPHA))
    if bg=='line':
        ev_style='Boxed'
        extra=re.sub(r'\\(?:bord|shad)[\d.]+|\\[34][ca]&H[0-9A-Fa-f]+&','',extra)+BS+'shad0'+BS+'3c'+bgc+BS+'3a'+bga
    em=size*fit/100          # libass line height (= font size) as drawn, so boxes follow the shrink-to-fit scale
    spoken=keep_space if 'caption_reveal' in nk else anim in ('build_up','pop_in','one_by_one')      # words enter one at a time
    blur0=_last(extra,'blur','0')      # what a fade settles to: the style's own blur
    # a spoken word fading in: its fill, plus outline and shadow settling on the style's own alpha (Main: &H00& and &H99&);
    # on a bar (Boxed) the outline and shadow draw the bar, which keeps its opacity
    if ev_style=='Boxed':fade_from,fade_to=BS+'1a&HFF&',BS+'1a&H00&'
    else:fade_from,fade_to=BS+'1a&HFF&'+BS+'3a&HFF&'+BS+'4a&HFF&',BS+'1a&H00&'+BS+'3a'+_last(extra,'3a','&H00&')+BS+'4a'+_last(extra,'4a','&H99&')
    legacy_pop=(pop or anim in ('pop_in','one_by_one')) if inn is None else False
    fitter=(BS+'fscx'+str(fit)+BS+'fscy'+str(fit)) if fit<100 else ''

    def layout(visible):
        """word index -> (left, centre y, width) as libass places it; None when a glyph cannot be measured (no boxes then)."""
        rows=[r for r in ([k for k in visible if brk is None or k<brk],[k for k in visible if brk is not None and k>=brk]) if r]
        placed={}
        for j,row in enumerate(rows):
            total=caption_look.text_width(' '.join(cased[k] for k in row),font,size)
            if total is None:return None
            left=width/2-total*fit/200;cy=position+(j-(len(rows)-1)/2)*em
            for i,k in enumerate(row):
                ahead=caption_look.text_width(' '.join(cased[m] for m in row[:i])+' ',font,size) if i else 0
                own=caption_look.text_width(cased[k],font,size)
                if ahead is None or own is None:return None
                placed[k]=(left+ahead*fit/100,cy,own*fit/100)
        return placed

    def where(x,y,seg):
        t0,t1,d0,d1,ms=seg
        if d0==d1:return f'{BS}pos({round(x)},{round(y+d0)})'
        return f'{BS}move({round(x)},{round(y+d0)},{round(x)},{round(y+d1)},0,{ms})'

    def shape(a,b,x,y,w,h,r,colour,alpha,seg,fade_in):
        move=where(x,y,seg)
        fade=(BS+'alpha&HFF&'+BS+'t(0,150,'+BS+'alpha&H00&)') if fade_in else ''
        return f'Dialogue: 0,{stamp(a,True)},{stamp(b,True)},Main,,0,0,0,,{{{BS}an7{move}{BS}bord0{BS}shad0{BS}1c{colour}{BS}1a{alpha}{fade}{BS}p1}}{hooks.rounded(max(2,round(w)),max(2,round(h)),r)}'

    def event(a,b,visible,n,hidden=()):
        """Lines for [a,b]: `visible` word indexes drawn, `n` the word being spoken (None = whole line, nothing lit)."""
        entering=(lambda k:True) if n is None else ((lambda k:k==n) if spoken else (lambda k:n==0))
        line_level=n is None or n==0
        segs=[(a,b,0,0,0)]
        if line_level and inn=='bounce':
            segs=[s for s in ((a,min(b,a+.25),round(.6*em),-round(.1*em),250),(a+.25,min(b,a+.35),-round(.1*em),0,100),(a+.35,b,0,0,0)) if s[1]-s[0]>=.02]
        elif line_level and inn=='slide':
            segs=[s for s in ((a,min(b,a+.25),round(.5*em),0,250),(a+.25,b,0,0,0)) if s[1]-s[0]>=.02]
        placed=layout(visible) if (bg=='word' or (hl in ('pill','under') and n is not None)) else None
        # a pill needs the line measured (emoji, a script the font lacks: no): then this line gets the colour highlight, not a black word
        no_pill=hl=='pill' and n is not None and not (placed and n in placed)
        lit_tags,rest_tags=(style_at,style_rt) if no_pill else (at,rt)
        out=[]
        for si,seg in enumerate(segs):
            t0,t1=seg[0],seg[1];fresh=si==0
            if bg=='word' and placed:
                gap=caption_look.text_width('I I',font,size)-caption_look.text_width('II',font,size)      # boxes of neighbours must not overlap (alpha would double up)
                pad=max(2,round(gap*fit/200)-3)
                for k in visible:
                    x,y,w=placed[k];out.append(shape(t0,t1,x-pad,y-em*.46,w+2*pad,em*.92,round(em*.2),bgc,'&HFF&' if k in hidden else bga,seg,False))
            if n is not None and placed and n in placed and hl=='pill':
                x,y,w=placed[n];pad=round(em*.18);out.append(shape(t0,t1,x-pad,y-em*.46,w+2*pad,em*.92,round(em*.3),active,'&H00&',seg,fresh))
            if n is not None and placed and n in placed and hl=='under':
                x,y,w=placed[n];h=max(3,round(em*.14));out.append(shape(t0,t1,x,y+em*.34,w,h,h//2,active,'&H00&',seg,False))
            chunks=[]
            for i,k in enumerate(visible):
                lit=n is not None and k==n;mark=lit or punch[k];after=''
                colour=('&H00000000&' if (hl=='pill' and lit and not no_pill) else active) if mark else rest
                grow=118 if (hl=='scale' and lit) else 100
                tags=BS+'c'+colour+((lit_tags if mark else rest_tags))
                go=fresh and entering(k)
                if inn=='pop' and go:tags+=BS+'fscx'+sc(40)+BS+'fscy'+sc(40)+BS+'t(0,220,'+BS+'fscx'+sc(grow)+BS+'fscy'+sc(grow)+')'
                elif hl=='scale' and lit and fresh:tags+=BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+BS+'t(0,120,'+BS+'fscx'+sc(118)+BS+'fscy'+sc(118)+')'
                elif inn=='pop' or hl=='scale':tags+=BS+'fscx'+sc(grow)+BS+'fscy'+sc(grow)
                elif legacy_pop and lit:
                    pp=int(pop or 118);tags+=BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+BS+'t(0,110,'+BS+'fscx'+sc(pp)+BS+'fscy'+sc(pp)+')'+BS+'t(110,230,'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+')'
                    after='{'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+'}'      # the pop must not carry on into the next words
                if inn=='fade' and spoken and go and n is not None:tags+=fade_from+BS+'blur3'+BS+'t(0,250,'+fade_to+BS+'blur'+blur0+')'
                if k in hidden:tags+=BS+'alpha&HFF&'
                sep='' if i==0 else (BS+'N' if k==brk else ' ')
                chunks.append(sep+'{'+tags+'}'+cased[k]+after)
            head=BS+'c'+rest if n is None else ''
            if n is None and inn is None:head+=BS+'fad(90,0)'
            if inn=='fade' and not spoken and fresh and line_level:head+=BS+'fad(250,0)'+BS+'blur3'+BS+'t(0,250,'+BS+'blur'+blur0+')'
            if anim=='pop_in_line' and n==0 and inn is None and fresh:head+=BS+'fscx'+sc(82)+BS+'fscy'+sc(82)+BS+'t(0,140,'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+')'+BS+'fad(80,0)'
            cx=width//2
            text='{'+fitter+where(cx,position,seg)+BS+'fs'+str(size)+extra+head+'}'+''.join(chunks)
            stamp_a,stamp_b=stamp(t0,True),stamp(t1,True)
            if soft:
                sh=re.sub(r'\\bord[\d.]+','',text)
                sh=sh.replace(BS+'1a&H00&',BS+'1a&H60&')      # the copy keeps its own transparency and blur when a fade settles
                sh=re.sub(r'\\blur(?:3(?![\d.])|[\d.]+\))',lambda m:BS+'blur8'+(')' if m.group(0).endswith(')') else ''),sh)
                sh=re.sub(r'\\1?c&H[0-9A-Fa-f]+&',lambda m:BS+'c&H00000000&',sh)
                sh=re.sub(r'\\pos\((-?\d+),(-?\d+)\)',lambda m:f'{BS}pos({m.group(1)},{int(m.group(2))+sd})',sh)
                sh=re.sub(r'\\move\((-?\d+),(-?\d+),(-?\d+),(-?\d+),',lambda m:f'{BS}move({m.group(1)},{int(m.group(2))+sd},{m.group(3)},{int(m.group(4))+sd},',sh)
                sh=sh.replace('}',BS+'bord0'+BS+'blur8'+BS+'1a&H60&}',1)
                out.append(f'Dialogue: 0,{stamp_a},{stamp_b},Main,,0,0,0,,{sh}')
            out.append(f'Dialogue: 1,{stamp_a},{stamp_b},{ev_style},,0,0,0,,{text}')
        return out

    lines=[]
    everyone=list(range(len(group)))
    if full:
        return event(begin,end,everyone,None)
    for n,word in enumerate(group):
        a=max(begin,word['start']);b=group[n+1]['start'] if n+1<len(group) else end
        if n+1<len(group):b=min(b,max(word['end'],a)+0.8)
        if b<=a:continue
        if anim=='one_by_one':
            visible=[n]
            if word_fit:      # one word on screen: fitted to that word alone (layout, boxes and sc() read these)
                fit=word_fit(n);em=size*fit/100;fitter=(BS+'fscx'+str(fit)+BS+'fscy'+str(fit)) if fit<100 else ''
                sc=lambda v,f=fit:str(round(v*f/100))
        elif anim in ('build_up','pop_in') and not keep_space:visible=list(range(n+1))
        else:visible=everyone
        lines+=event(a,b,visible,n,range(n+1,len(group)) if keep_space else ())
    return lines

# ---- Hype captions (matched to the Skyftbl Shorts): line 1 white, line 2 italic in a colour that changes every group with a glow in
# that colour, a soft dark drop shadow under both (no hard outline), centred on the cam/game seam. Each word fades in as it is said,
# and the whole caption grows slowly (100 -> 105 %) while it is on screen. Short groups (<= 3 words) stay on one line.
# Stage directions (*STARTS RECORDING*) in cyan italic, revealed word by word.
HYPE_DRIFT=5            # % the caption grows over its time on screen
HYPE_IN=130             # ms a new word takes to fade in
HYPE_STAGE='#39F3FF'

def hype_y(layout,top,caption_y,W,H):
    """The seam the Hype lines sit on when the caption height was left at its default (1450): the bottom of the facecam (stack),
    the top of it (bottom), else the middle of the frame. None when the caption height was moved."""
    if caption_y!=1450:return None
    if layout=='stack':return int(top*H)//2*2
    if layout=='bottom':return H-int(top*H)//2*2
    return round(H/2)

def _glow(colour,scale):
    """Tags that turn a text event into its glow: a wide blurred outline in `colour`, no fill."""
    return f'{BS}bord{round(14*scale)}{BS}blur{round(9*scale)}{BS}3c{colour}{BS}1a&HFF&{BS}3a&HA0&{BS}shad0'

def _shadow(scale):
    """A thin dark rim and a soft drop shadow (blurred: with an outline, libass blurs only the rim and shadow, the fill stays sharp)."""
    return (f'{BS}bord{max(1,round(2*scale))}{BS}3c&H00000000&{BS}3a&H90&{BS}shad{max(1,round(5*scale))}{BS}4c&H00000000&'
            f'{BS}4a&H60&{BS}blur{max(1,round(3*scale))}')

def hype_break(cased):
    """Where a Hype group's second line starts: None for 1-3 words (one line), else the word boundary nearest the middle by
    characters, a tie going to the longer first line."""
    if len(cased)<4:return None
    total=len(' '.join(cased));best=None
    for i in range(1,len(cased)):
        left=len(' '.join(cased[:i]));gap=abs(left-(total-left-1))
        if best is None or gap<=best[0]:best=(gap,i)
    return best[1]

def hype_one_line_accent(cased):
    """A one-line Hype group is drawn in the accent when it is 1-2 words or ends with '!', else white."""
    return len(cased)<=2 or str(cased[-1]).rstrip().endswith('!')

def _ms(v):return max(0,round(v*1000))

_FADE_IN=lambda t0:(BS+'1a&HFF&'+BS+'3a&HFF&'+BS+'4a&HFF&'+BS+'t('+str(t0)+','+str(t0+HYPE_IN)+','+BS+'1a&H00&'+BS+'3a&H90&'+BS+'4a&H60&)')
_GLOW_IN=lambda t0:(BS+'3a&HFF&'+BS+'t('+str(t0)+','+str(t0+HYPE_IN)+','+BS+'3a&HA0&)')

def stage_events(stages,style,width,height,position,scale):
    """Dialogue lines for the stage directions [{at, dur, text}] (stored without asterisks): *TEXT* centred at `position`. The hype
    style: cyan italic with a cyan glow (Layer 1) and a soft shadow (Layer 2), the words fading in one after another over the first
    .5 s; other styles: white with a dark outline on Layer 2. Bad entries are skipped."""
    from brands import ass_color
    font=STYLE_FONTS.get(style,'Arial');mult=FONT_SCALE.get(font,1)
    size=round(66*mult*scale)
    out=[]
    for s in stages or ():
        try:at=float(s['at']);dur=float(s['dur']);text=' '.join(safe(s.get('text') or '').split())
        except (TypeError,KeyError,ValueError,AttributeError,OverflowError):continue
        if not text or not math.isfinite(at) or not math.isfinite(dur) or at<0 or dur<=0:continue
        line='*'+text.upper()+'*'
        fit=caption_look.fit_scale(line,font,size,width-100*width/1080,floor=25)
        y=position-round(size*1.02) if (isinstance(s,dict) and s.get('up') is True) else position      # 'up': one line above the captions
        head=f'{BS}an5{BS}pos({width//2},{y})'+(f'{BS}fscx{fit}{BS}fscy{fit}' if fit<100 else '')+f'{BS}fs{size}'
        a,b=stamp(at,True),stamp(at+dur,True)
        if style!='hype':
            out.append(f'Dialogue: 2,{a},{b},Main,,0,0,0,,{{{head}{BS}bord{round(5*mult*scale)}{BS}3c&H00000000&{BS}shad0{BS}c&H00FFFFFF&}}{line}')
            continue
        cyan=ass_color(HYPE_STAGE);parts=line.split(' ');step=min(.5,dur/3)/max(1,len(parts))
        body=lambda fade:''.join(('' if i==0 else ' ')+'{'+fade(_ms(i*step))+'}'+p for i,p in enumerate(parts))
        out.append(f'Dialogue: 1,{a},{b},Main,,0,0,0,,{{{head}{BS}i1{BS}c{cyan}{_glow(cyan,scale)}}}'+body(_GLOW_IN))
        out.append(f'Dialogue: 2,{a},{b},Main,,0,0,0,,{{{head}{BS}i1{BS}c{cyan}{_shadow(scale)}}}'+body(_FADE_IN))
    return out

def _hype(group,gi,begin,end,cased,brk,size,fit,width,position,extra,rest,scale,punch=None):
    """Dialogue lines of one Hype caption group (`gi` = its index). Two lines when `brk` splits it: line 1 in `rest` (white, the AI's
    punch words in the accent), line 2 italic in HYPE_ACCENTS[gi]; one line: the accent (italic) when hype_one_line_accent, else
    white. Each line: a Layer 0 glow (accent words only) and a Layer 1 text event with the soft shadow. One event per spoken word:
    that word fades in over HYPE_IN ms from 112 %, the words not said yet keep their place but are invisible, and every word grows
    with the caption's slow drift (100 -> 100 + HYPE_DRIFT % from the group's first word to its end)."""
    from brands import ass_color
    accent=ass_color(HYPE_ACCENTS[gi%len(HYPE_ACCENTS)])
    punch=list(punch or [])+[False]*len(group)
    if brk:rows=[(list(range(brk)),rest,False),(list(range(brk,len(group))),accent,True)]
    else:
        lit=hype_one_line_accent(cased)
        rows=[(list(range(len(group))),accent if lit else rest,lit)]
    em=size*fit/100*.92
    span=max(.01,end-begin)
    grow=lambda t:100+HYPE_DRIFT*min(1,max(0,(t-begin)/span))
    sc=lambda v:str(round(v*fit/100))
    scale_tag=lambda v:BS+'fscx'+sc(v)+BS+'fscy'+sc(v)
    out=[]
    for n,word in enumerate(group):
        a=max(begin,word['start']);b=group[n+1]['start'] if n+1<len(group) else end
        if n+1<len(group):b=min(b,max(word['end'],a)+0.8)      # quiet part: the line goes away instead of hanging on screen
        if b<=a:continue
        ga,gb,ms=grow(a),grow(b),_ms(b-a)
        for j,(row,colour,lit) in enumerate(rows):
            if row[0]>n:continue        # nothing of this line said yet
            y=round(position+(j-(len(rows)-1)/2)*em)
            text,glow,glows=[],[],False
            for i,k in enumerate(row):
                c=accent if (not lit and punch[k]) else colour
                bright=lit or (not lit and punch[k])
                glows=glows or bright
                if k==n:      # the newest word: from 112 % and invisible to its place, then on with the drift
                    size_tags=scale_tag(ga*1.12)+BS+'t(0,'+str(HYPE_IN)+','+scale_tag(ga)+')'+BS+'t('+str(HYPE_IN)+','+str(max(ms,HYPE_IN+1))+','+scale_tag(gb)+')'
                    t=BS+'c'+c+size_tags+_FADE_IN(0)
                    g=BS+'3c'+c+size_tags+(_GLOW_IN(0) if bright else BS+'alpha&HFF&')
                else:
                    size_tags=scale_tag(ga)+BS+'t(0,'+str(ms)+','+scale_tag(gb)+')'
                    hide=BS+'alpha&HFF&' if k>n else ''
                    t=BS+'c'+c+size_tags+hide
                    g=BS+'3c'+c+size_tags+(hide if bright else BS+'alpha&HFF&')
                sep='' if i==0 else ' '
                text.append(sep+'{'+t+'}'+cased[k]);glow.append(sep+'{'+g+'}'+cased[k])
            head=f'{BS}an5{BS}pos({width//2},{y}){BS}fs{size}{BS}fsp{round(3*scale)}'+(BS+'i1' if lit else '')
            sa,sb=stamp(a,True),stamp(b,True)
            if glows:out.append(f'Dialogue: 0,{sa},{sb},Main,,0,0,0,,{{{head}{_glow(colour,scale)}}}'+''.join(glow))
            out.append(f'Dialogue: 1,{sa},{sb},Main,,0,0,0,,{{{head}{_shadow(scale)}}}'+''.join(text))
    return out

def write(words,style,folder,name,hook='',position=1450,hook_y=300,width=1080,height=1920,anim='highlight',appearance=None):
    from brands import appearance as validate_appearance,ass_color
    custom=validate_appearance(appearance or {})
    try:nk=caption_look.validate(appearance or {})      # new look keys present in this appearance (none = the old code path)
    except ValueError:nk={}
    starred=(appearance or {}).get('caption_star') is True
    if starred:words=[{**w,'text':star(w['text'])} for w in words]
    scale=min(width/1080,height/1920)
    # Font fallback resolves Hindi through installed Windows Nirmala UI.
    ass=['[Script Info]','ScriptType: v4.00+',f'PlayResX: {width}',f'PlayResY: {height}','WrapStyle: 2',
         '[V4+ Styles]','Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
         'Style: Main,Arial,72,&H00FFFFFF,&H0000FFFF,&H00100B18,&H99000000,-1,0,0,0,100,100,0,0,1,5,2,5,50,50,0,1',
         '[Events]','Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text']
    ass.insert(8,'Style: Boxed,Arial,72,&H00FFFFFF,&H0000FFFF,&H00181018,&H00000000,-1,0,0,0,100,100,0,0,3,14,0,5,50,50,0,1')
    font=custom.get('caption_font') or STYLE_FONTS.get(style,'Arial')
    if font!='Arial':
        ass[7]=ass[7].replace('Main,Arial,','Main,'+font+',');ass[8]=ass[8].replace('Boxed,Arial,','Boxed,'+font+',')
    if font in BUNDLED_FONTS:   # these are already heavy weights: the Bold flag would smear them with fake emboldening
        ass[7]=ass[7].replace(',-1,0,0,0,100,100,',',0,0,0,0,100,100,',1);ass[8]=ass[8].replace(',-1,0,0,0,100,100,',',0,0,0,0,100,100,',1)
    font_mult=FONT_SCALE.get(font,1)
    flags=STYLE_FLAGS.get(style,{})
    if flags.get('anim') and anim=='highlight':anim=flags['anim']
    font_size=custom.get('caption_size',STYLES.get(style,('','','',58,0))[3])
    # 1G: punch words chosen by the AI stay in the highlight colour all the time, not only while spoken
    punch={re.sub(r'[^\wऀ-ॿ]','',str(p).lower()) for p in ((appearance or {}).get('punch_words') or [])[:8] if str(p).strip()}
    punch.discard('')
    is_punch=lambda text:re.sub(r'[^\wऀ-ॿ]','',str(text).lower()) in punch
    two=2 if nk.get('caption_lines')==2 else 1
    fancy=any(k in nk for k in ('caption_lines','caption_bg','caption_hl','caption_in','caption_reveal')) or nk.get('caption_shadow')=='soft'
    if 'caption_reveal' in nk:anim='build_up' if nk['caption_reveal']=='spoken' else 'highlight'
    srt=[];groups=group_words(words,max_words=(flags.get('max_words') or custom.get('caption_max_words',DEFAULT_WORDS))*two,max_chars=int((width-100*width/1080)/(font_size*scale*0.62))*two)
    for i,group in enumerate(groups):
        if not group:continue
        begin=group[0]['start'];end=group[-1]['end']
        line=' '.join(safe(w['text']) for w in group)
        srt.append(f'{i+1}\n{stamp(begin)} --> {stamp(end)}\n{line}\n')
        rest,active,extra,size,pop=(('&H00FFFFFF&','&H00FFFFFF&',BS+'bord3',58,0) if style=='clean' else STYLES[style])
        rest=ass_color(custom['caption_color']) if 'caption_color' in custom else rest
        active=ass_color(custom['caption_active']) if 'caption_active' in custom else active
        if 'caption_outline' in custom:extra+=BS+'3c'+ass_color(custom['caption_outline'])
        size=round(custom.get('caption_size',size)*font_mult*scale)
        cs=(lambda v:v.lower()) if (style=='clean' or flags.get('lower')) else ((lambda v:v) if flags.get('mixed') else (lambda v:v.upper()))
        if 'caption_case' in nk:cs={'upper':lambda v:v.upper(),'lower':lambda v:v.lower(),'normal':lambda v:v}[nk['caption_case']]
        if 'caption_outline_w' in nk:extra+=BS+'bord'+str(round(nk['caption_outline_w']*font_mult*scale))
        if 'caption_shadow' in nk:
            extra=re.sub(r'\\4c&H[0-9A-Fa-f]+&','',extra)
            d=round(nk.get('caption_shadow_d',4)*scale)
            if nk['caption_shadow']=='hard':extra+=BS+'shad'+str(d)+BS+'4a&H00&'+BS+'4c'+(ass_color(custom['caption_outline']) if 'caption_outline' in custom else _last(extra,'3c','&H00100B18&'))
            else:extra+=BS+'shad0'+BS+'4a&HFF&'
        ev_style=flags.get('style','Main');at=flags.get('active_tags','');rt=flags.get('rest_tags','')
        # Fit: libass does not wrap (WrapStyle 2), so a line wider than the safe width is shrunk with scx/scy; lines that fit stay untouched
        cw_=[cs(safe(w['text'])) for w in group]
        fit=_fit(cw_,font,size,appearance,width,pop,anim,two)
        # one_by_one shows a single word at a time: each event is fitted to its own word, not the whole group
        word_fit=(lambda k,cw_=cw_,size=size:_fit([cw_[k]],font,size,appearance,width,pop,anim,two)) if anim=='one_by_one' else None
        brk=_break(cw_) if two>1 else None
        sc=lambda v:str(round(v*fit/100))
        place=lambda f:(BS+'fscx'+str(f)+BS+'fscy'+str(f) if f<100 else '')+BS+'pos('+str(width//2)+','+str(position)+')'+BS+'fs'+str(size)+extra
        pos=place(fit)
        if flags.get('hype'):
            ass.extend(_hype(group,i,begin,end,cw_,hype_break(cw_) if two>1 else None,size,fit,width,position,extra,rest,scale,[is_punch(w['text']) for w in group]))
            continue
        if fancy:
            ass.extend(_fancy(group=group,begin=begin,end=end,cased=[cs(safe(w['text'])) for w in group],brk=brk,nk=nk,font=font,size=size,fit=fit,sc=sc,
                              width=width,position=position,extra=extra,rest=rest,active=active,at=at,rt=rt,pop=pop,anim=anim,ev_style=ev_style,
                              punch=[is_punch(w['text']) for w in group],scale=scale,full=(anim=='full_line' or (style=='clean' and anim=='highlight' and 'caption_active' not in custom)) and 'caption_reveal' not in nk,
                              word_fit=word_fit))
            continue
        if anim=='full_line' or (style=='clean' and anim=='highlight' and 'caption_active' not in custom):
            text='{'+pos+BS+'c'+rest+BS+'fad(90,0)}'+' '.join(('{'+BS+'c'+active+'}'+cs(safe(w['text']))+'{'+BS+'c'+rest+'}') if is_punch(w['text']) else cs(safe(w['text'])) for w in group)
            ass.append(f'Dialogue: 1,{stamp(begin,True)},{stamp(end,True)},{ev_style},,0,0,0,,{text}')
            continue
        for n,word in enumerate(group):
            a=max(begin,word['start']);b=group[n+1]['start'] if n+1<len(group) else end
            if n+1<len(group):b=min(b,max(word['end'],a)+0.8)      # quiet part: the line goes away instead of hanging on screen
            if b<=a:continue
            if anim=='one_by_one':visible=[n];fit=word_fit(n);pos=place(fit)      # sc() reads the new fit too
            elif anim in ('build_up','pop_in'):visible=list(range(n+1))
            else:visible=list(range(len(group)))          # highlight, pop_in_line
            chunks=[]
            for k in visible:
                t=cs(safe(group[k]['text']));newest=(k==n)
                if newest and (pop or anim in ('pop_in','one_by_one')):
                    pp=str(pop or 118)
                    chunks.append('{'+BS+'c'+active+at+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+BS+'t(0,110,'+BS+'fscx'+sc(int(pp))+BS+'fscy'+sc(int(pp))+')'+BS+'t(110,230,'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+')}'+t+'{'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+'}')
                else:chunks.append('{'+BS+'c'+((active+at) if (newest or is_punch(group[k]['text'])) else (rest+rt))+'}'+t)
            lead=(BS+'fscx'+sc(82)+BS+'fscy'+sc(82)+BS+'t(0,140,'+BS+'fscx'+sc(100)+BS+'fscy'+sc(100)+')'+BS+'fad(80,0)') if (anim=='pop_in_line' and n==0) else ''
            text='{'+pos+lead+'}'+' '.join(chunks)
            ass.append(f'Dialogue: 1,{stamp(a,True)},{stamp(b,True)},{ev_style},,0,0,0,,{text}')
    look=appearance or {}
    if look.get('hype') is True and look.get('hype_stage') and isinstance(look['hype_stage'],list):      # Hype stage directions
        stages=[{**s,'text':star(str(s.get('text') or ''))} if (starred and isinstance(s,dict)) else s for s in look['hype_stage']]
        ass.extend(stage_events(stages,style,width,height,position,scale))
    if hook.strip():
        import hooks,headings
        lines=hook_lines(hook,width=max(12,int(width/(82*scale*.6))))
        # The hook's box and wrap are measured for bold Arial. Montserrat Black at FONT_SCALE draws about as wide as that, so the hook
        # gets its own Montserrat style, every \fs is scaled by the same factor and the faux \b1 is dropped (the face is already black).
        hs=FONT_SCALE[HOOK_FONT]
        ass.insert(9,f'Style: Hook,{HOOK_FONT},72,&H00FFFFFF,&H0000FFFF,&H00100B18,&H99000000,0,0,0,0,100,100,0,0,1,5,2,5,50,50,0,1')
        # The heading goes UNDER the captions (10 layers down): a caption that crosses it stays readable, as in the Editor preview.
        under=lambda e:re.sub(r'^Dialogue: (\d+),',lambda m:'Dialogue: '+str(int(m.group(1))-10)+',',e)
        ass.extend(under(re.sub(r'\\fs(\d+)',lambda m:BS+'fs'+str(round(int(m.group(1))*hs)),e.replace(',Main,,',',Hook,,',1).replace(BS+'b1','')))
                   for e in hooks.events(lines,width,height,hook_y,scale,appearance or {},drawable=headings.drawable(headings.clean(hook)),
                                         emoji=(appearance or {}).get('hook_emoji') is True))
    (folder/(name+'.ass')).write_text('\n'.join(ass),encoding='utf-8')
    (folder/(name+'.srt')).write_text('\n'.join(srt),encoding='utf-8')
    return name+'.ass',name+'.srt'
