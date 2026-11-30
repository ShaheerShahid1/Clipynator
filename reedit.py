"""Native saved-clip editing. Never download, discover moments or invoke ASR here."""
import json
import math
import threading
import time
import uuid
from pathlib import Path
from fastapi import HTTPException

CHANGE_KEYS = {'voice_volume','aspect','resolution','fps','layout','top','cam','game','caption_style','caption_y','captions','hook','title','post_caption','streamer_only'}
from styling import KEYS as STYLE_KEYS
from brands import KEYS as BRAND_KEYS,appearance
from hooks import KEYS as HOOK_KEYS,settings as hook_settings
from clip_effects import KEYS as CLIP_EFFECTS_KEYS
import caption_look
import hype
CHANGE_KEYS = CHANGE_KEYS | set(STYLE_KEYS)
CHANGE_KEYS = CHANGE_KEYS | set(BRAND_KEYS)
CHANGE_KEYS = CHANGE_KEYS | set(HOOK_KEYS)
CHANGE_KEYS = CHANGE_KEYS | set(CLIP_EFFECTS_KEYS)
CHANGE_KEYS = CHANGE_KEYS | set(caption_look.KEYS)
CHANGE_KEYS = CHANGE_KEYS | set(hype.KEYS)

def trim_words(words, shift, length):
    """Move subtitle word times for a clip that now starts `shift` seconds later (negative = earlier) and lasts `length` seconds.
    Words that fall outside the new clip are dropped; words cut by an edge are shortened. Times are relative to the clip start."""
    out=[]
    for w in words or []:
        a=float(w['start'])-shift;z=float(w['end'])-shift
        if z<=0.02 or a>=length-0.02:continue
        a=max(0.0,a);z=min(length,z)
        if z-a>=0.02:out.append({**w,'start':round(a,3),'end':round(z,3)})
    return out

def latest_file(data, file):
    """If a clip was re-edited, its newer version is the one to work on (stale cards still point at the old file)."""
    seen=set()
    while isinstance(file,str) and file.isalnum() and file not in seen:
        seen.add(file);path=data/(file+'.json')
        try:newer=json.loads(path.read_text(encoding='utf-8')).get('superseded_by')
        except (OSError,ValueError):break
        if not newer:break
        file=newer
    return file

# Clips being re-rendered by an Apply that has not finished. A second Apply on them used to start a second job from the same
# originals (their superseded_by is only written when each new version is done), so every clip came out twice.
_busy=set()
_busy_lock=threading.Lock()

def orphaned_copies(data):
    """Re-edits whose original points at a different new version: the extra copy left by two Applies on the same clip."""
    newer,parent={},{}
    for path in data.glob('*.json'):
        if path.name.endswith(('.state.json','.words.json','.request.json')):continue
        try:record=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        if record.get('superseded_by'):newer[path.stem]=record['superseded_by']
        rev=(record.get('settings') or {}).get('revision_of')
        if rev:parent[path.stem]=rev
    return {clip for clip,rev in parent.items() if newer.get(rev) not in (None,clip)}

def ancestors(data, file):
    """Older file names that this clip replaced (result cards on screen may still hold one of them)."""
    out=[];todo=[file]
    while todo:
        cur=todo.pop()
        for path in data.glob('*.json'):
            if path.name.endswith(('.state.json','.words.json','.request.json')):continue
            try:
                if json.loads(path.read_text(encoding='utf-8')).get('superseded_by')==cur and path.stem not in out:
                    out.append(path.stem);todo.append(path.stem)
            except (OSError,ValueError):pass
    return out

def read_record(data, file):
    if not isinstance(file,str) or not file.isalnum():
        raise HTTPException(400,'Choose a saved clip.')
    path=data/(file+'.json')
    if not path.exists(): raise HTTPException(404,'Saved clip not found.')
    record=json.loads(path.read_text(encoding='utf-8'))
    if record.get('result',{}).get('status')!='done':
        raise HTTPException(400,'This clip has not finished exporting.')
    return record

def saved_words(data, file, record):
    settings=record.get('settings',{})
    if isinstance(settings.get('words'),list): return settings['words']
    # Recover old exports' existing SRT instead of silently transcribing again.
    path=data/(file+'.srt')
    if not path.exists():
        if record.get('result',{}).get('caption_words',0):
            raise HTTPException(409,'No saved subtitles for this older clip. Import its SRT or generate subtitles once.')
        return []
    def seconds(value):
        h,m,s=value.replace(',','.').split(':');return int(h)*3600+int(m)*60+float(s)
    words=[]
    for block in path.read_text(encoding='utf-8-sig').strip().split('\n\n'):
        lines=block.splitlines()
        if len(lines)<3 or '-->' not in lines[1]:continue
        a,b=lines[1].split('-->');a,b=seconds(a.strip()),seconds(b.strip())
        tokens=' '.join(lines[2:]).split()
        for i,text in enumerate(tokens):
            words.append({'start':a+(b-a)*i/len(tokens),'end':a+(b-a)*(i+1)/len(tokens),'text':text})
    return words

def attach(app,data,state,probe,export,save):
    # Legacy batches can be recovered from their persisted job records.
    def group_map():
        mapping={}
        for path in data.glob('*.state.json'):
            try:
                record=json.loads(path.read_text(encoding='utf-8'))
                for clip in record.get('clips',[]):
                    if clip.get('file'):
                        mapping[clip['file']]={'batch_id':path.name.split('.')[0],
                            'source_url':record.get('source',{}).get('url') or record.get('url','')}
            except (ValueError,OSError):pass
        return mapping

    def metadata(file,record,groups=None):
        settings=record['settings'];legacy=(groups or group_map()).get(file,{})
        return {'batch_id':settings.get('batch_id') or legacy.get('batch_id') or record.get('source'),
                'source_url':settings.get('source_url') or legacy.get('source_url','')}

    def video_files(anchor,base,groups=None):
        """Every finished, not-superseded clip made from the same video as `anchor`."""
        groups=groups or group_map();meta=metadata(anchor,base,groups);files=[];hidden=orphaned_copies(data)
        for path in data.glob('*.json'):
            if path.name.endswith(('.state.json','.words.json','.request.json')):continue
            try:
                record=read_record(data,path.stem)
                if record.get('superseded_by') or path.stem in hidden:continue
                candidate=metadata(path.stem,record,groups)
                same_url=bool(meta['source_url']) and candidate['source_url']==meta['source_url']
                same_batch=candidate['batch_id']==meta['batch_id']
                # Uploaded / local videos have no link: the same saved source file is the same video.
                same_source=not meta['source_url'] and not candidate['source_url'] and record.get('source')==base.get('source')
                if same_url or same_batch or same_source:files.append(path.stem)
            except (HTTPException,ValueError,OSError,KeyError):pass
        if anchor not in files:files.append(anchor)
        return files

    app.reedit_video_files=video_files
    app.reedit_metadata=metadata
    app.reedit_groups=group_map

    def creator_info(settings):
        """{'id','name','clips': [files]} of the saved creator this clip belongs to (Creators page), else None."""
        try:
            import creators
            c=creators.creator_of(creators.read_store(data),settings)
            if not c:return None
            hidden=orphaned_copies(data)
            return {'id':c['id'],'name':c.get('display_name') or c['name'],'clips':[f for f in creators.clips_of(data,c['id']) if f not in hidden]}
        except Exception:return None

    @app.get('/clips/{file}/edit')
    def editor(file:str):
        file=latest_file(data,file);record=read_record(data,file);settings=record['settings'];source=record['source']
        who=creator_info(settings)
        if not source.isalnum() or not (data/(source+'.mp4')).exists():
            raise HTTPException(409,'Original source is unavailable. Restore it to edit this clip without downloading again.')
        return {'file':file,'settings':{**settings,'words':saved_words(data,file,record)},
                'source':{'id':source,**probe(data/(source+'.mp4'))},'origin':(lambda o:{'id':o,**probe(data/(o+'.mp4'))} if o and o.isalnum() and (data/(o+'.mp4')).exists() else None)(settings.get('origin_id')),'video_clips':len(video_files(file,record)),
                'creator':{'id':who['id'],'name':who['name'],'clips':len(who['clips'])} if who else None,**metadata(file,record)}

    @app.post('/clips/reedit')
    def apply(body:dict):
        anchor=latest_file(data,str(body.get('file','')));base=read_record(data,anchor)
        changes=body.get('changes',{})
        if not isinstance(changes,dict) or set(changes)-CHANGE_KEYS:
            raise HTTPException(400,'Choose supported layout or caption settings.')
        groups=group_map();meta=metadata(anchor,base,groups)
        files=body.get('files')
        if files is None:
            files=[anchor]
            if body.get('scope')=='video':files=video_files(anchor,base,groups)
            elif body.get('scope')=='creator':      # every clip of this clip's creator (Creators page)
                who=creator_info(base['settings'])
                if not who:raise HTTPException(400,'This clip is not from a saved creator. Add them on the Creators page first.')
                files=list(dict.fromkeys([anchor]+who['clips']))[:100]
        if not isinstance(files,list) or not files or len(files)>100 or any(not isinstance(x,str) for x in files):
            raise HTTPException(400,'Select between 1 and 100 saved clips.')
        files=list(dict.fromkeys(latest_file(data,f) for f in files));prepared=[]
        with _busy_lock:busy=_busy.intersection(files)
        if busy:raise HTTPException(409,'These clips are still being updated by your last Apply. Wait for it to finish.')
        trim=body.get('trim')       # {'start','end'} in seconds of the saved video: cut the clip shorter (or a little longer)
        if trim is not None:
            try:trim_start=float(trim['start']);trim_end=float(trim['end'])
            except (KeyError,TypeError,ValueError):raise HTTPException(400,'Trim needs a start and an end in seconds.')
            if len(files)!=1:raise HTTPException(400,'Trim works on one clip at a time. Use "Only this clip".')
            if not (math.isfinite(trim_start) and math.isfinite(trim_end)) or trim_start<0 or not 3<=trim_end-trim_start<=180:
                raise HTTPException(400,'A clip must be between 3 and 180 seconds long.')
        for file in files:
            record=read_record(data,file);settings=dict(record['settings'])
            settings.update(changes)
            if trim is not None or body.get('segments') is not None:   # cut: auto Hype cues and the stage directions are placed again
                settings.pop('hype_span',None);settings.pop('hype_stage',None)
            # Each clip keeps its own transcript, title, hook and timing in a batch.
            if len(files)>1:
                for key in ('title','hook','post_caption'):settings[key]=record['settings'].get(key,'')
            if file!=anchor or 'hype_caps' not in changes:hype.keep_caps(settings,record['settings'])   # its own captions to restore
            settings['words']=saved_words(data,file,record)
            if file==anchor and 'words' in body:
                if not isinstance(body['words'],list):raise HTTPException(400,'Invalid subtitle words.')
                settings['words']=body['words']
            settings['revision_of']=file
            settings.update(metadata(file,record,groups))
            source=record['source']
            if not source.isalnum() or not (data/(source+'.mp4')).exists():
                raise HTTPException(409,'A saved source is missing; no clips were changed.')
            settings['id']=source
            if body.get('segments') is not None:
                import segments
                if len(files)!=1:raise HTTPException(400,'Cutting pieces works on one clip at a time. Use "Only this clip".')
                origin=settings.get('origin_id') or source
                if not origin.isalnum() or not (data/(origin+'.mp4')).exists():raise HTTPException(409,'The original video is missing, so it cannot be cut again.')
                try:
                    pieces=segments.validate(body['segments'],probe(data/(origin+'.mp4'))['duration'])
                    settings['id']=segments.build(data,origin,pieces)
                except ValueError as error:raise HTTPException(400,str(error))
                except RuntimeError as error:raise HTTPException(500,str(error))
                settings['origin_id']=origin;settings['segments']=[{'start':a,'end':b} for a,b in pieces]
                settings['start']=0.0;settings['end']=round(sum(b-a for a,b in pieces),3)
                if trim is not None:raise HTTPException(400,'Use either trim or pieces, not both.')
            if trim is not None:
                have=probe(data/(source+'.mp4'))['duration']
                if trim_end>have+.05:raise HTTPException(400,f'The saved video is only {have:.1f}s long here, so the end cannot be later than that.')
                settings['words']=trim_words(settings['words'],trim_start-float(settings['start']),trim_end-trim_start)
                if 'hype_cues' in settings:settings['hype_cues']=hype.trim_cues(settings['hype_cues'],trim_start-float(settings['start']),trim_end-trim_start)
                if 'hype_music_pts' in settings:settings['hype_music_pts']=hype.trim_points(settings['hype_music_pts'],trim_start-float(settings['start']),trim_end-trim_start)
                settings['start']=trim_start;settings['end']=trim_end
            # Validate all inputs synchronously before scheduling any work.
            try:caption_look.validate(settings)
            except ValueError as error:raise HTTPException(400,str(error))
            from layouts import geometry, output_settings
            try:
                width,height,_=output_settings(settings)
                appearance(settings)
                hook_settings(settings)
                geometry(settings.get('layout','stack'),settings.get('top',.32),width,height)
                from captions import STYLE_NAMES,DEFAULT_STYLE
                if settings.get('caption_style',DEFAULT_STYLE) not in STYLE_NAMES:raise ValueError()
                if not 400<=int(settings.get('caption_y',1450))<=1750:raise ValueError()
                for key in ('cam','game'):
                    vals=[float(settings[key][k]) for k in ('x','y','w','h')]
                    if not all(map(math.isfinite,vals)) or min(vals)<0 or min(vals[2:])<.01:raise ValueError()
                for word in settings['words']:
                    a,z=float(word['start']),float(word['end'])
                    if not math.isfinite(a) or not math.isfinite(z) or not 0<=a<z<=settings['end']-settings['start']+.1:raise ValueError()
                    if not isinstance(word['text'],str):raise ValueError()
            except (ValueError,KeyError,TypeError,OverflowError):raise HTTPException(400,'Check layout, caption timings and crop regions.')
            prepared.append((file,record,settings))
        with _busy_lock:
            if _busy.intersection(files):raise HTTPException(409,'These clips are still being updated by your last Apply. Wait for it to finish.')
            _busy.update(files)
        job=uuid.uuid4().hex
        save(job,{'id':job,'kind':'reedit','status':'running','stage':'Applying saved edits','progress':0,'clips':[],
                  'reused':{'download':True,'highlights':True,'transcript':True},'total':len(prepared)})
        def work():
            began=time.monotonic();clips=[]
            try:
                for i,(file,old,settings) in enumerate(prepared):
                    save(job,{'stage':f"Updating clip {i+1} of {len(prepared)}: {settings.get('title') or 'clip'}",'progress':i/len(prepared)})
                    child=export(settings)['job']
                    while state.get(child,{}).get('status')=='running':time.sleep(.2)
                    result=state[child]
                    if result['status']!='done':raise RuntimeError(result.get('error','Export failed'))
                    old['superseded_by']=child
                    path=data/(file+'.json');temp=path.with_suffix('.json.tmp')
                    temp.write_text(json.dumps(old,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
                    import autopost;autopost.clip_replaced(data,file,child)      # its Discord review follows it, new preview
                    clips.append({'file':child,'previous':file,'was':ancestors(data,file),'title':settings.get('title','Edited clip'),'srt':result.get('srt')})
                    save(job,{'clips':clips,'progress':(i+1)/len(prepared),'stage':f'Updated {i+1}/{len(prepared)}'})
                save(job,{'status':'done','stage':'Edits applied','elapsed_seconds':round(time.monotonic()-began,2)})
            except Exception as error:save(job,{'status':'error','error':str(error)[-600:]})
            finally:
                with _busy_lock:_busy.difference_update(files)
        threading.Thread(target=work,daemon=True).start()
        return {'job':job,'clips':len(prepared)}
