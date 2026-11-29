"""Independent word-timed ASR, editable transcript and styled ASS/SRT."""
from pathlib import Path
from translit import to_hinglish
import caption_look
import json,os,re,threading,subprocess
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
})
STYLE_FLAGS={
 'tiktok':{'mixed':True},
 'pill':{'mixed':True,'active_tags':r'\1c&H00000000&\3c&H0058FBD4&\bord16\shad0','rest_tags':r'\1c&H00FFFFFF&\3c&H00000000&\bord4\shad0'},
 'oneword':{'max_words':1,'anim':'one_by_one'},
 'cine':{'lower':True},
 'boxed':{'mixed':True,'style':'Boxed'},
 'outlined':{'mixed':True},
}
DEFAULT_STYLE='karaoke'
DEFAULT_WORDS=3   # words per caption line (was 4): bigger, faster lines read better on Shorts
STYLE_NAMES=tuple(STYLES)+('clean',)

# Bundled Shorts fonts (fonts/, SIL OFL / Apache, licences in fonts/licenses). Every style used to fall back to Arial.
STYLE_FONTS={'gta':'Bangers','bold':'Montserrat Black','hormozi':'Montserrat Black','mrbeast':'Luckiest Guy','karaoke':'Poppins Black',
 'tiktok':'Poppins ExtraBold','pill':'Poppins ExtraBold','oneword':'Anton','cine':'Poppins SemiBold','boxed':'Poppins ExtraBold',
 'outlined':'Archivo Black','comic':'Bangers','clean':'Poppins SemiBold','softneon':'Poppins ExtraBold'}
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

def group_words(words,max_words=4,max_chars=24,gap=0.45):
    """2-4 word caption groups that follow the speech: break after punctuation or a pause, never mid-phrase padding."""
    groups=[];cur=[]
    for i,w in enumerate(words):
        cur.append(w)
        nxt=words[i+1] if i+1<len(words) else None
        text=w['text'].rstrip()
        chars=sum(len(x['text'])+1 for x in cur)
        stop=nxt is None or len(cur)>=max_words or (len(cur)>=2 and (text[-1:] in '.?!,;:।…' or nxt['start']-w['end']>gap)) or (len(cur)>=2 and chars+len(nxt['text'])>max_chars)
        if stop:groups.append(cur);cur=[]
    # a lone trailing word reads badly: merge it into the previous group when that stays <=4 words
    if len(groups)>1 and len(groups[-1])==1 and len(groups[-2])<max_words and groups[-1][0]['start']-groups[-2][-1]['end']<gap:
        lone=groups.pop();groups[-1]+=lone       # (groups[-2]+=groups.pop() stored into the wrong group after the pop)
    if max_words>1 and len(groups)>1 and len(groups[-1])==1 and len(groups[-2])>=max_words:     # 4+1 -> 3+2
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
    groups=group_words(words,max_words=flags.get('max_words') or custom.get('caption_max_words',DEFAULT_WORDS),max_chars=int((1080-100)/(font_size*0.62)))
    index={id(w):i for i,w in enumerate(words)}
    boxed=flags.get('style')=='Boxed'
    outline=_hex(_last(extra,'3c','&H00100B18&'))
    shadow=_hex(_last(extra,'4c','&H99000000&'))
    pill=_hex(_last(flags.get('active_tags',''),'3c','')) if style=='pill' else None
    cap=LIBASS_CAP100.get(font)
    css_size=libass_size*cap/100/_css_cap(font) if cap else libass_size*.8      # a system font nobody measured: close enough
    return {'font':font,'bold':font not in BUNDLED_FONTS,'size':round(css_size,1),
            'rest':_hex(rest)[0],'active':_hex(active)[0],
            'outline':0 if boxed else float(_last(extra,'bord',5)),'outline_color':outline[0],
            'shadow':0 if boxed else float(_last(extra,'shad',2)),'shadow_color':shadow[0],'shadow_opacity':shadow[1],
            'case':'lower' if (style=='clean' or flags.get('lower')) else 'mixed' if flags.get('mixed') else 'upper',
            'highlight':not (anim=='full_line' or (style=='clean' and anim=='highlight' and 'caption_active' not in custom)),
            'boxed':_hex(_last(extra,'3c','&H00181018&'))[0] if boxed else None,
            'pill':pill[0] if pill else None,'pill_text':_hex(_last(flags.get('active_tags',''),'1c',''))[0] if pill else None,
            'y':position,'groups':[[index[id(w)] for w in g] for g in groups if g]}

def write(words,style,folder,name,hook='',position=1450,hook_y=300,width=1080,height=1920,anim='highlight',appearance=None):
    from brands import appearance as validate_appearance,ass_color
    custom=validate_appearance(appearance or {})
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
    srt=[];groups=group_words(words,max_words=flags.get('max_words') or custom.get('caption_max_words',DEFAULT_WORDS),max_chars=int((width-100*width/1080)/(font_size*scale*0.62)))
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
        ev_style=flags.get('style','Main');at=flags.get('active_tags','');rt=flags.get('rest_tags','')
        # Fit: libass does not wrap (WrapStyle 2), so a line wider than the safe width is shrunk with scx/scy; lines that fit stay untouched
        look=appearance or {}
        try:cw=float(look['caption_width']) if 60<=float(look.get('caption_width') or 0)<=92 else None
        except (TypeError,ValueError):cw=None
        safe_px=cw/100*width if cw else width-100*width/1080
        grows=bool(pop) or anim in ('pop_in','one_by_one') or look.get('caption_hl')=='scale'
        fit=caption_look.fit_scale(' '.join(cs(safe(w['text'])) for w in group),font,size,safe_px,1.18 if grows else 1.0)
        if fit<=50:   # fit_scale stops at 50 %; an unbreakable monster word needs more than that to stay on screen (never below 25 %)
            raw=caption_look.text_width(' '.join(cs(safe(w['text'])) for w in group),font,size)
            if raw and raw*(1.18 if grows else 1.0)*fit/100>safe_px:fit=max(25,int(safe_px*100/(raw*(1.18 if grows else 1.0))))
        sc=lambda v:str(round(v*fit/100))
        pos=(BS+'fscx'+str(fit)+BS+'fscy'+str(fit) if fit<100 else '')+BS+'pos('+str(width//2)+','+str(position)+')'+BS+'fs'+str(size)+extra
        if anim=='full_line' or (style=='clean' and anim=='highlight' and 'caption_active' not in custom):
            text='{'+pos+BS+'c'+rest+BS+'fad(90,0)}'+' '.join(('{'+BS+'c'+active+'}'+cs(safe(w['text']))+'{'+BS+'c'+rest+'}') if is_punch(w['text']) else cs(safe(w['text'])) for w in group)
            ass.append(f'Dialogue: 1,{stamp(begin,True)},{stamp(end,True)},{ev_style},,0,0,0,,{text}')
            continue
        for n,word in enumerate(group):
            a=max(begin,word['start']);b=group[n+1]['start'] if n+1<len(group) else end
            if n+1<len(group):b=min(b,max(word['end'],a)+0.8)      # quiet part: the line goes away instead of hanging on screen
            if b<=a:continue
            if anim=='one_by_one':visible=[n]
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
    if hook.strip():
        import hooks
        lines=hook_lines(hook,width=max(12,int(width/(82*scale*.6))))
        # The hook's box and wrap are measured for bold Arial. Montserrat Black at FONT_SCALE draws about as wide as that, so the hook
        # gets its own Montserrat style, every \fs is scaled by the same factor and the faux \b1 is dropped (the face is already black).
        hs=FONT_SCALE[HOOK_FONT]
        ass.insert(9,f'Style: Hook,{HOOK_FONT},72,&H00FFFFFF,&H0000FFFF,&H00100B18,&H99000000,0,0,0,0,100,100,0,0,1,5,2,5,50,50,0,1')
        ass.extend(re.sub(r'\\fs(\d+)',lambda m:BS+'fs'+str(round(int(m.group(1))*hs)),e.replace(',Main,,',',Hook,,',1).replace(BS+'b1',''))
                   for e in hooks.events(lines,width,height,hook_y,scale,appearance or {}))
    (folder/(name+'.ass')).write_text('\n'.join(ass),encoding='utf-8')
    (folder/(name+'.srt')).write_text('\n'.join(srt),encoding='utf-8')
    return name+'.ass',name+'.srt'
