"""hypedraw.js (Editor Hype tab + preview): its constants and effect maths mirror hype.py / hype_fx.py / captions.py (tested
from node against Python), what it sends passes hype.settings, switching it on/off swaps the captions, the preview draws the
effects at their times, cue sounds play as the playhead crosses them, and editor.js is hooked up."""
import json
import math
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import captions  # noqa: E402
import hype  # noqa: E402
import hype_fx  # noqa: E402
import hype_sounds  # noqa: E402
import layouts  # noqa: E402

NODE = shutil.which('node') or 'C:/Program Files/nodejs/node.exe'
# hypedraw.js alone, with a stub EditorApi (length 10 s) that records applyPreset / touch calls, a stub fetch and Audio
PRELUDE = ("const fs=require('fs'),vm=require('vm');const presets=[],touched=[],fetched=[],audio=[],commits=[],L={};"
           "const ctx={window:{},document:{addEventListener(t,f){(L[t]=L[t]||[]).push(f);}},console,setTimeout,clearTimeout,Promise,"
           "fetch:async(url,o)=>{fetched.push([url,o&&o.body?JSON.parse(o.body):null]);return {ok:true,json:async()=>(globalThis.REPLY||{})};},"
           "Audio:function(src){audio.push('new:'+src);this.src=src;this.paused=true;this.play=()=>{this.paused=false;audio.push('play:'+src);return Promise.resolve();};"
           "this.pause=()=>{this.paused=true;audio.push('pause:'+src);};}};"
           "vm.createContext(ctx);vm.runInContext(fs.readFileSync(FILE,'utf8'),ctx);const D=ctx.window.HypeDraw;"
           "let LEN=10,CUR=null;ctx.window.EditorApi={length:()=>LEN,file:()=>'clip1',state:()=>CUR,"
           "applyPreset:n=>{presets.push(n);if(n==='hype'&&CUR){CUR.caption_style='hype';CUR.captions=true;}},touch:k=>touched.push(k),"
           "commit:f=>{commits.push(1);f();}};")
# a fake event: target with a dataset inside .hy-pane; closest('[data-x]') finds itself when it has data-x
EVENT = ("function ev(attrs,type){const el={type:attrs.type||'',checked:attrs.checked,value:attrs.value,dataset:attrs.dataset||{},"
         "closest(s){if(s.includes('hy-pane'))return {};const m=/\\[data-([a-z]+)\\]/.exec(s);"
         "if(m&&this.dataset[m[1]]!==undefined)return this;return null;}};return {type,target:el};}"
         "const commit=f=>f();const later=f=>new Promise(r=>setTimeout(()=>r(f()),30));")
# a 2D context that records every method call [name, ...args] and every property set ['=name', value]
REC_CTX = ("const calls=[];const rec=new Proxy({globalAlpha:1},{get(t,k){if(k in t)return t[k];"
           "return (...a)=>{calls.push([k,...a.map(x=>typeof x==='number'||typeof x==='string'?x:null)]);return {width:10,addColorStop(){}};};},"
           "set(t,k,v){calls.push(['='+String(k),typeof v==='object'?null:v]);t[k]=v;return true;}});"
           "const texts=()=>calls.filter(c=>c[0]==='fillText').map(c=>c[1]);const named=n=>calls.filter(c=>c[0]===n);")
CUES = [{'kind': 'zoom', 'at': 1.0, 'dur': .87, 'sound': 'basic/boom.wav', 'auto': True, 'focus': 'middle'},
        {'kind': 'shake', 'at': 2.0, 'dur': .4, 'sound': 'basic/impact.wav', 'auto': True}]
PLACED = {'hype_cues': [{'kind': 'zoom', 'at': 1.2, 'dur': .87, 'sound': 'basic/boom.wav', 'auto': True, 'focus': 'middle'},
                        {'kind': 'emoji', 'at': 3.5, 'dur': .9, 'sound': 'basic/pop.wav', 'auto': True, 'emoji': '😂'},
                        {'kind': 'flash', 'at': 6.0, 'dur': .15, 'sound': None, 'auto': True, 'color': '#FFFFFF'},
                        {'kind': 'zoom', 'at': 11.5, 'dur': .87, 'sound': None, 'auto': True, 'focus': 'middle'}],
          'hype_end': {'text': 'HE WAS NOT READY', 'emoji': '😂'}, 'hype_stage': [{'at': 8.0, 'dur': 1.5, 'text': 'STARTS RECORDING'}],
          'hype_span': 10.0}


def node(code):
    out = subprocess.run([NODE, '-'], input='const FILE=' + json.dumps(str(ROOT / 'hypedraw.js')) + ';' + PRELUDE + code,
                         capture_output=True, text=True, encoding='utf-8', timeout=120)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


def py_hype_y(layout, top, caption_y):
    """captions.hype_y at 1080x1920 (Task 7); the brief's formula until that lands here."""
    if hasattr(captions, 'hype_y'):
        return captions.hype_y(layout, top, caption_y, 1080, 1920)
    if caption_y != 1450:
        return None
    if layout == 'stack':
        return int(top * 1920) // 2 * 2
    if layout == 'bottom':
        return 1920 - int(top * 1920) // 2 * 2
    return round(1920 / 2)


@unittest.skipUnless(os.path.exists(NODE) or shutil.which('node'), 'node is not installed')
class HypeDrawJs(unittest.TestCase):
    def test_constants_mirror_python(self):
        got = node('console.log(JSON.stringify({s:D.STYLE_KEYS,l:D.LEVELS,k:D.KINDS,e:D.EMOJI,d:D.DUR,c:D.END_CARD,a:D.ACCENTS,f:D.FLASH_COLOURS,'
                   'm:D.MAX_CUES,g:D.MIN_GAP,b:D.BASICS,st:D.SOUND_TAGS,et:D.EMOJI_TAGS,cap:D.CAP_KEYS,fx:D.FX}));')
        self.assertEqual(tuple(got['s']), hype.STYLE_KEYS)
        self.assertEqual(tuple(got['l']), hype.LEVELS)
        self.assertEqual(tuple(got['k']), hype.KINDS)
        self.assertEqual(tuple(got['e']), hype.EMOJI)
        self.assertEqual(got['d'], hype.DUR)
        self.assertEqual(got['c'], hype.END_CARD)
        self.assertEqual(tuple(got['a']), getattr(captions, 'HYPE_ACCENTS', ('#B266FF', '#FFE600', '#39FF14', '#FF3B3B')))
        self.assertEqual(tuple(got['f']), hype.FLASH_COLOURS)
        self.assertEqual(got['m'], hype.MAX_CUES)
        self.assertEqual(got['g'], hype.MIN_GAP)
        self.assertEqual(tuple(got['b']), tuple(hype_sounds.BASICS))
        self.assertEqual({k: tuple(v) for k, v in got['st'].items()}, hype.SOUND_TAGS)
        self.assertEqual({k: tuple(v) for k, v in got['et'].items()}, hype.EMOJI_TAGS)
        self.assertNotIn('caption_y', got['cap'])               # where the captions sit is not part of their look
        self.assertTrue(set(got['cap']) <= set(hype.CAPTION_KEYS) | {'caption_star'}, got['cap'])
        self.assertTrue({'caption_style', 'caption_font', 'caption_active', *__import__('caption_look').KEYS} <= set(got['cap']))
        fx = got['fx']
        for name in ('ZOOM', 'SHAKE_ZOOM', 'SHAKE_AMP', 'FLASH_ALPHA', 'CARD_DIM', 'CARD_SAT', 'ACCENT', 'EMOJI_PAD', 'CARD_EMOJI', 'CARD_GAP',
                     'SPEED_CORE', 'SPEED_CORE_ALPHA', 'STREAKS'):
            self.assertEqual(fx[name], getattr(hype_fx, name), name)
        self.assertEqual(fx['SPEED_RED'], '#%02X%02X%02X' % hype_fx.SPEED_RED)

    def test_maths_match_python(self):
        ts = [round(n * .01, 10) for n in range(301)]
        other = [{'kind': 'zoom', 'at': .5, 'dur': .4}, {'kind': 'zoom', 'at': .7, 'dur': .87}, {'kind': 'shake', 'at': 1.0, 'dur': 2.0},
                 {'kind': 'shake', 'at': 1.2, 'dur': .4}, {'kind': 'flash', 'at': 2.0, 'dur': .15}]
        got = node('const ts=' + json.dumps(ts) + ',A=' + json.dumps(CUES) + ',B=' + json.dumps(other) + ';'
                   'console.log(JSON.stringify(ts.map(t=>[D.zoomValue(A,t),D.shakeOffset(A,t,1080),D.popScale(t-1),D.emojiAlpha(t-1),'
                   'D.zoomValue(B,t),D.shakeOffset(B,t,1080),D.popScale(t),D.emojiAlpha(t)])));')
        for t, (z, sh, pop, alpha, z2, sh2, pop0, alpha0) in zip(ts, got):
            self.assertAlmostEqual(z, hype_fx.zoom_value(CUES, t), delta=1e-6, msg=t)
            self.assertAlmostEqual(z2, hype_fx.zoom_value(other, t), delta=1e-6, msg=t)
            for js, py in ((sh, hype_fx.shake_offset(CUES, t, 1080)), (sh2, hype_fx.shake_offset(other, t, 1080))):
                self.assertEqual(len(js), 2)
                self.assertAlmostEqual(js[0], py[0], delta=1e-6, msg=t)
                self.assertAlmostEqual(js[1], py[1], delta=1e-6, msg=t)
            self.assertAlmostEqual(pop, hype_fx.pop_scale(t - 1), delta=1e-6, msg=t)
            self.assertAlmostEqual(alpha, hype_fx.emoji_alpha(t - 1), delta=1e-6, msg=t)
            self.assertAlmostEqual(pop0, hype_fx.pop_scale(t), delta=1e-6, msg=t)
            self.assertAlmostEqual(alpha0, hype_fx.emoji_alpha(t), delta=1e-6, msg=t)
        boxes = [(y, W, H, n) for y in (400, 614, 1450, 1750) for W, H in ((1080, 1920), (720, 1280), (1080, 1080), (1081, 1921)) for n in range(4)]
        got = node('const B=' + json.dumps(boxes) + ';console.log(JSON.stringify(B.map(([y,W,H,n])=>[D.emojiBox(y,W,H,n),D.emojiPad(Math.floor(.2*W+.5))])));')
        for (y, W, H, n), (box, pad) in zip(boxes, got):
            self.assertEqual(tuple(box), hype_fx.emoji_box(y, W, H, n), (y, W, H, n))
            self.assertEqual(pad, hype_fx.emoji_pad(hype_fx.emoji_box(y, W, H, n)[2]))
        cases = [(name, top, y) for name, _, _ in layouts.CATALOG for top in (.2, .32, .5) for y in (400, 614, 1450, 1750)]
        got = node('const C=' + json.dumps(cases) + ';console.log(JSON.stringify(C.map(([n,t,y])=>D.hypeY(n,t,y))));')
        for (name, top, y), js in zip(cases, got):
            self.assertEqual(js, py_hype_y(name, top, y), (name, top, y))

    def test_speed_lines_match_python(self):
        cases = [(W, H, v, i) for W, H in ((1080, 1920), (540, 960)) for v in range(3) for i in range(11)]
        got = node('const C=' + json.dumps(cases) + ';console.log(JSON.stringify(C.map(([W,H,v,i])=>D.streaks(W,H,v,i))));')
        for (W, H, v, i), js in zip(cases, got):
            py = hype_fx.streaks(W, H, v, i)
            self.assertEqual(len(js), len(py))
            for a, b in zip(js, py):
                for x, y in zip(a, b):
                    self.assertAlmostEqual(x, y, delta=1e-6, msg=(W, H, v, i))

    def test_changes(self):
        got = node(EVENT + 'const a={caption_style:"karaoke",captions:true};D.load(a,{},{});const untouched=D.changes(a),untouchedStyle=D.styleChanges(a);'
                   'globalThis.REPLY=' + json.dumps(PLACED) + ';'
                   'const b={caption_style:"karaoke",captions:true,caption_font:"",caption_lines:""};CUR=b;D.load(b,{},{});'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:true},"change"),b,commit,()=>{});'
                   'later(()=>{const on=D.changes(b),style=D.styleChanges(b),place=fetched.slice();'
                   'const c={caption_style:"hype",captions:true};CUR=c;D.load(c,{hype:true,hype_level:"max",hype_cues:' + json.dumps(CUES) + ',hype_span:10},{});'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:false},"change"),c,commit,()=>{});const off=D.changes(c);'
                   'const d={caption_style:"hype",captions:true};CUR=d;D.load(d,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10},{});'
                   'D.event(ev({dataset:{hynudge:"1:1"}},"click"),d,commit,()=>{});const moved=D.changes(d);'
                   'console.log(JSON.stringify([untouched,untouchedStyle,on,style,place,off,moved,b.hype_cues.length]));});')
        untouched, untouched_style, on, style, place, off, moved, n = got
        self.assertEqual(untouched, {})
        self.assertEqual(untouched_style, {})
        self.assertEqual(place, [['/hype/place', {'file': 'clip1', 'hype_level': 'medium', 'hype_famous': False, 'keep': []}]])
        self.assertEqual(n, 4)
        self.assertEqual(set(on), {'hype', 'hype_level', 'hype_famous', 'hype_music', 'hype_caps', 'hype_cues', 'hype_end', 'hype_stage', 'hype_span'})
        self.assertEqual(on['hype_span'], 10)
        self.assertEqual([c['at'] for c in on['hype_cues']], [1.2, 3.5, 6.0])      # the cue past the clip's end is left out
        self.assertEqual(on['hype_caps'], {'caption_style': 'karaoke', 'captions': True})
        hs = hype.settings(on)
        self.assertTrue(hs['hype'])
        self.assertEqual(len(hs['hype_cues']), 3)
        self.assertEqual(hs['hype_end'], {'text': 'HE WAS NOT READY', 'emoji': '😂'})
        self.assertEqual(set(style), set(hype.STYLE_KEYS))
        self.assertEqual(off, {'hype': False})
        self.assertIsNone(hype.settings(off))
        self.assertEqual(moved['hype_cues'][1]['at'], 2.1)
        self.assertFalse(moved['hype_cues'][1]['auto'])
        self.assertTrue(moved['hype_cues'][0]['auto'])
        self.assertEqual(moved['hype_span'], 10)
        hype.settings(moved)

    def test_sound_and_music_controls(self):
        lib = {'sounds': [{'file': 'basic/boom.wav', 'name': 'boom', 'seconds': 1.1, 'tags': ['boom'], 'famous': False}], 'music': []}
        got = node(EVENT + 'const s={caption_style:"hype",captions:true};CUR=s;D.load(s,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10},{});'
                   'D.setLibrary(' + json.dumps(lib) + ');const r=[];'
                   'D.event(ev({dataset:{hysel:"0"}},"click"),s,commit,()=>{});r.push(D.pane(s,{}));'
                   'D.event(ev({dataset:{hysvol:"0"},type:"range",value:"150"},"change"),s,commit,()=>{});'
                   'D.event(ev({dataset:{hyscut:"0"},type:"range",value:"0.4"},"change"),s,commit,()=>{});r.push(D.changes(s).hype_cues[0]);'
                   'D.event(ev({dataset:{hyscut:"0"},type:"range",value:"1.1"},"change"),s,commit,()=>{});r.push(D.changes(s).hype_cues[0]);'
                   'D.event(ev({dataset:{hysoundreset:"0"}},"click"),s,commit,()=>{});r.push(D.changes(s).hype_cues[0]);'
                   'D.event(ev({dataset:{hy:"mvol"},type:"range",value:"60"},"change"),s,commit,()=>{});'
                   'D.event(ev({dataset:{hy:"mpadd"}},"click"),s,commit,()=>{});'
                   'D.event(ev({dataset:{hympvol:"0"},type:"range",value:"20"},"change"),s,commit,()=>{});'
                   'r.push(D.changes(s));r.push(D.pane(s,{}));r.push(D.scopeProblem(s,"video"));'
                   'r.push([D.musicLevel({hype_music_pts:[{at:2,vol:1},{at:4,vol:0}]},3),D.musicLevel({hype_music_pts:[{at:2,vol:1},{at:4,vol:0}]},9),D.musicLevel({},3)]);'
                   'D.event(ev({dataset:{hympdel:"0"}},"click"),s,commit,()=>{});r.push(D.changes(s));'
                   'console.log(JSON.stringify(r));')
        pane1, cut, full, reset, after, pane2, scope, levels, deleted = got
        self.assertIn('data-hysvol="0"', pane1)                       # the selected cue shows its sound controls
        self.assertIn('max="1.10"', pane1)                            # the length slider runs to the sound's own length
        self.assertEqual((cut['vol'], cut['cut'], cut['auto']), (1.5, .4, False))
        self.assertNotIn('cut', full)                                 # the whole sound again: no cut stored
        self.assertNotIn('vol', reset)
        self.assertNotIn('cut', reset)
        self.assertEqual(after['hype_music_vol'], .6)
        self.assertEqual(after['hype_music_pts'], [{'at': 0, 'vol': .2}])
        self.assertIn('data-hympvol="0"', pane2)
        self.assertIn('Music volume', pane2)
        self.assertIn('music', scope)                                 # a music edit belongs to this clip
        self.assertEqual(levels, [.5, 0, 1])
        self.assertEqual(deleted['hype_music_pts'], [])               # the last point removed: [] is sent, so saved ones go too
        hs = hype.settings(after)
        self.assertEqual(hs['hype_music_pts'], [{'at': 0, 'vol': .2}])
        self.assertEqual(hs['hype_music_vol'], .6)
        self.assertEqual(hype.settings({**after, 'hype_cues': [cut]})['hype_cues'][0]['cut'], .4)

    def test_music_preview_and_start(self):
        got = node(EVENT + 'globalThis.REPLY={track:"Happy/love me again.MP3"};'
                   'const s={caption_style:"hype",captions:true};CUR=s;D.load(s,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10,hype_music_start:4},{});'
                   'const ctx2={save(){},restore(){},scale(){},fillRect(){},fillText(){},measureText(){return {width:10};},translate(){},beginPath(){},moveTo(){},lineTo(){},closePath(){},fill(){}};'
                   'D.paint(ctx2,s,1.0,540,960,true);'
                   'later(()=>{D.paint(ctx2,s,1.5,540,960,true);const r=[fetched.map(f=>f[0]),audio.slice(),D.pane(s,{})];'
                   'D.event(ev({dataset:{hy:"mstart"},type:"range",value:"30.5"},"change"),s,commit,()=>{});r.push(D.changes(s).hype_music_start);'
                   'D.paint(ctx2,s,2.0,540,960,false);r.push(audio.slice(-1)[0]);'
                   'console.log(JSON.stringify(r));});')
        urls, audio, pane, start, last = got
        self.assertIn('/hype/music_pick?file=clip1&choice=auto', urls)
        self.assertIn('new:/hype/music/Happy/love%20me%20again.MP3', audio)
        self.assertIn('play:/hype/music/Happy/love%20me%20again.MP3', audio)      # plays along with the preview
        self.assertIn('♪ love me again · Happy', pane)
        self.assertIn('data-hy="mstart"', pane)
        self.assertEqual(start, 30.5)
        self.assertEqual(last, 'pause:/hype/music/Happy/love%20me%20again.MP3')   # paused with the video
        self.assertEqual(hype.settings({'hype': True, 'hype_music_start': start})['hype_music_start'], 30.5)

    def test_cue_edits(self):
        lib = {'sounds': [{'file': 'basic/boom.wav', 'name': 'boom', 'tags': ['boom'], 'famous': False},
                          {'file': 'basic/whoosh.wav', 'name': 'whoosh', 'tags': ['whoosh'], 'famous': False},
                          {'file': 'meme/07-taco-bell.wav', 'name': 'Taco bell', 'tags': ['impact', 'hype'], 'famous': True}], 'music': []}
        got = node(EVENT + 'const s={caption_style:"hype",captions:true};CUR=s;D.load(s,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10},{});'
                   'D.setLibrary(' + json.dumps(lib) + ');'
                   'const r=[];D.paint({save(){},restore(){},scale(){},fillRect(){},fillText(){},strokeText(){},measureText(){return {width:10};},beginPath(){},moveTo(){},lineTo(){},closePath(){},fill(){},translate(){}},s,4.0,540,960,false);'
                   'D.event(ev({dataset:{hyadd:"flash"}},"click"),s,commit,()=>{});r.push(JSON.parse(JSON.stringify(s.hype_cues)));'
                   'D.event(ev({dataset:{hysound:"0"},type:"select-one",value:"basic/whoosh.wav"},"change"),s,commit,()=>{});r.push(JSON.parse(JSON.stringify(s.hype_cues)));'
                   'D.event(ev({dataset:{hydel:"1"}},"click"),s,commit,()=>{});r.push(JSON.parse(JSON.stringify(s.hype_cues)));'
                   'D.event(ev({dataset:{hynudge:"0:-1"}},"click"),s,commit,()=>{});r.push(JSON.parse(JSON.stringify(s.hype_cues)));'
                   'const pane=D.pane(s,{});r.push(pane);'
                   'console.log(JSON.stringify(r.concat([D.clampAt(9.97,.87,10),D.clampAt(-1,.4,10),D.clampAt(3.333,.4,10),D.clampAt(5,.87,10)])));')
        added, swapped, deleted, nudged, pane, hi, lo, snap, mid = got
        self.assertEqual([c['kind'] for c in added], ['zoom', 'shake', 'flash'])
        self.assertEqual(added[2]['at'], 4.0)
        self.assertFalse(added[2]['auto'])
        self.assertEqual(added[2]['sound'], 'basic/camera.wav')
        self.assertEqual(added[2]['color'], hype.FLASH_COLOURS[0])
        self.assertEqual(swapped[0]['sound'], 'basic/whoosh.wav')
        self.assertFalse(swapped[0]['auto'])
        self.assertTrue(swapped[1]['auto'])
        self.assertEqual([c['kind'] for c in deleted], ['zoom', 'flash'])
        self.assertAlmostEqual(nudged[0]['at'], .9)
        for cues in (added, swapped, deleted, nudged):
            hype.settings({'hype': True, 'hype_cues': cues})
        self.assertNotIn('Taco bell', pane)                    # famous sounds only when allowed
        self.assertIn('basic/whoosh.wav', pane)
        self.assertLess(hi, 10 - .87)
        self.assertAlmostEqual(hi / .05, round(hi / .05))
        self.assertEqual(lo, 0)
        self.assertAlmostEqual(snap, 3.35)
        self.assertEqual(mid, 5)

    def test_switch_captions(self):
        got = node(EVENT + 'const s={caption_style:"karaoke",captions:true,caption_font:"Anton",caption_lines:2,caption_case:"",caption_hl:"pill"};CUR=s;D.load(s,{},{});'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:true},"change"),s,commit,()=>{});'
                   'const caps=JSON.parse(JSON.stringify(s.hype_caps)),p1=presets.slice();s.caption_font="";s.caption_lines="";s.caption_hl="color";'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:false},"change"),s,commit,()=>{});'
                   'const back={style:s.caption_style,font:s.caption_font,lines:s.caption_lines,hl:s.caption_hl,caps:s.hype_caps,hype:s.hype};'
                   'const t={caption_style:"hype",captions:true};CUR=t;D.load(t,{hype:true,hype_cues:[],hype_span:10},{});presets.length=0;'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:false},"change"),t,commit,()=>{});'
                   'console.log(JSON.stringify([caps,p1,back,presets,touched.includes("caption_lines"),touched.includes("caption_hl")]));')
        caps, first, back, second, t_lines, t_hl = got
        self.assertEqual(caps, {'caption_style': 'karaoke', 'caption_font': 'Anton', 'caption_lines': 2, 'caption_hl': 'pill', 'captions': True})
        hype.settings({'hype_caps': caps})
        self.assertEqual(first, ['hype'])
        self.assertEqual(back, {'style': 'karaoke', 'font': 'Anton', 'lines': 2, 'hl': 'pill', 'caps': None, 'hype': False})
        self.assertEqual(second, ['karaoke'])
        self.assertTrue(t_lines and t_hl)

    def test_level_change_replaces_keeping_manual(self):
        manual = dict(CUES[1], auto=False)
        got = node(EVENT + 'globalThis.REPLY=' + json.dumps(PLACED) + ';const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:' + json.dumps([CUES[0], manual]) + ',hype_span:10,hype_end:{text:"MINE",emoji:"🔥"}},{});'
                   'D.event(ev({dataset:{hylevel:"max"}},"click"),s,commit,()=>{});'
                   'later(()=>console.log(JSON.stringify([fetched,s.hype_level,s.hype_end,s.hype_cues.length])));')
        fetched, level, end, n = got
        self.assertEqual(level, 'max')
        self.assertEqual(fetched[0][1]['hype_level'], 'max')
        self.assertEqual(fetched[0][1]['keep'], [manual])
        self.assertEqual(end, {'text': 'MINE', 'emoji': '🔥'})       # the owner's ending line stays
        self.assertEqual(n, 4)

    def test_pane(self):
        got = node('const on={caption_style:"hype",captions:true};D.load(on,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10,'
                   'hype_caps:{caption_style:"karaoke"}},{});const off={caption_style:"karaoke"};D.load(off,{},{});'
                   'const css=[];ctx.document.getElementById=()=>null;ctx.document.createElement=()=>({});ctx.document.head={appendChild:e=>css.push(e)};'
                   'console.log(JSON.stringify([D.pane(on,{}),D.pane(off,{}),css.map(e=>e.id+" "+e.textContent).join("")]));')
        on, off, css = got
        for text in ('hy-pane', 'Hype edit', 'Light', 'Medium', 'Max', 'Allow famous meme sounds', 'Music', 'Ending', *hype.EMOJI, 'Zoom',
                     'Shake', 'Flash', 'Speed lines', 'Emoji', 'Whoosh', 'Re-place automatically', 'Preview ending', 'data-hytl',
                     'maxlength="30"', '0:01.0 · Zoom', '0:02.0 · Shake', 'Captions switched to Hype. Turn Hype edit off to get your previous captions back.',
                     'every 3–4 s', 'Auto', 'None'):
            self.assertIn(text, on)
        self.assertIn('Hype edit', off)
        self.assertIn('Adds zooms, shakes, flashes, emoji, sounds, music and an ending card, placed for you.', off)
        self.assertNotIn('Re-place', off)
        self.assertIn('hy-css', css)
        self.assertIn('#ff6a3d', css)
        self.assertIn('!important', css)
        self.assertIn('#clip-editor-view', css)

    def test_paint(self):
        code = (REC_CTX + 'const run=(st,settings,vt,fn)=>{calls.length=0;CUR=st;D.load(st,settings,{});(fn||D.paint)(rec,st,vt,540,960,false);return calls.slice();};'
                'const on=(cues,extra)=>Object.assign({hype:true,hype_cues:cues,hype_span:10,hype_end:{text:"",emoji:""}},extra||{});'
                'const flash=[{kind:"flash",at:1.0,dur:.15,color:"#FFE600",auto:true,sound:null}];'
                'const emo=[{kind:"emoji",at:2.0,dur:.9,emoji:"😂",auto:true,sound:null}];'
                'const zoom=[{kind:"zoom",at:1.0,dur:.87,focus:"middle",auto:true,sound:null}];'
                'const speed=[{kind:"speed",at:5.0,dur:.35,auto:true,sound:null}];'
                'const base={caption_style:"hype",captions:true,caption_y:1450,layout:"stack",top:.32};'
                'const f=[.5,1.05,1.2,2].map(t=>run(Object.assign({},base),on(flash),t).filter(c=>c[0]==="fillRect").length);'
                'const e=[2.3,3.0].map(t=>run(Object.assign({},base),on(emo),t).filter(c=>c[0]==="fillText").map(c=>c[1]));'
                'const stage=run(Object.assign({},base),on([],{hype_stage:[{at:4.0,dur:2,text:"STARTS RECORDING"}]}),4.5).filter(c=>c[0]==="fillText").map(c=>c[1]);'
                'const nocap=run(Object.assign({},base,{captions:false}),on([],{hype_stage:[{at:4.0,dur:2,text:"STARTS RECORDING"}]}),4.5).filter(c=>c[0]==="fillText").length;'
                'const end=run(Object.assign({},base),on([],{hype_end:{text:"HE WAS NOT READY",emoji:"😂"}}),10).filter(c=>c[0]==="fillText").map(c=>c[1]);'
                'const early=run(Object.assign({},base),on([],{hype_end:{text:"HE WAS NOT READY",emoji:"😂"}}),5).filter(c=>c[0]==="fillText").length;'
                'const loop=run(Object.assign({},base,{loop_end:true}),on([],{hype_end:{text:"HE WAS NOT READY",emoji:"😂"}}),10).filter(c=>c[0]==="fillText").length;'
                'const z=run(Object.assign({},base),on(zoom),1.3,D.transform).filter(c=>c[0]==="scale");'
                'const zf=run(Object.assign({},base),on(zoom),1.3,D.transform).filter(c=>c[0]==="=filter").map(c=>c[1]);'
                'const sp=run(Object.assign({},base),on(speed),5.1).filter(c=>c[0]==="fill").length;'
                'const offP=run(Object.assign({},base),{hype_cues:flash.concat(emo,zoom),hype_end:{text:"HE WAS NOT READY",emoji:"😂"}},1.05).length;'
                'const offT=run(Object.assign({},base),{hype_cues:zoom},1.3,D.transform).length;'
                'const offE=run(Object.assign({},base),{hype:false,hype_end:{text:"HE WAS NOT READY",emoji:"😂"}},10).length;'
                'console.log(JSON.stringify({f,e,stage,nocap,end,early,loop,z,zf,sp,offP,offT,offE}));')
        got = node(code)
        self.assertEqual(got['f'], [0, 1, 0, 0])
        self.assertEqual(got['e'][0][:1], ['😂'])
        self.assertEqual(got['e'][1], [])
        self.assertIn('*STARTS RECORDING*', got['stage'])
        self.assertEqual(got['nocap'], 0)
        joined = ' '.join(got['end'])
        for word in ('HE', 'WAS', 'NOT', 'READY', '😂'):
            self.assertIn(word, joined)
        self.assertEqual(got['early'], 0)
        self.assertEqual(got['loop'], 0)                         # a loop ending gets no card
        self.assertTrue(got['z'])
        self.assertAlmostEqual(got['z'][0][1], 1.18, delta=1e-9)
        self.assertAlmostEqual(got['z'][0][2], 1.18, delta=1e-9)
        self.assertEqual(got['zf'], ['saturate(1.15) contrast(1.06)'])
        self.assertGreater(got['sp'], 0)
        self.assertEqual((got['offP'], got['offT'], got['offE']), (0, 0, 0))

    def test_sound_on_cross(self):
        code = (REC_CTX + 'const st={hype:true,captions:false,hype_cues:[{kind:"zoom",at:2.0,dur:.87,sound:"basic/boom.wav",auto:true,focus:"middle"}],hype_span:10};'
                'CUR=st;D.load(st,st,{});const p=(vt,playing)=>D.paint(rec,st,vt,540,960,playing);'
                'p(1.9,false);p(2.1,false);const paused=audio.slice();D.load(st,st,{});'
                'p(1.9,true);p(2.1,true);p(2.3,true);const once=audio.slice();'
                'p(1.95,true);p(2.05,true);const again=audio.slice();'
                'p(1.0,true);p(4.0,true);const jump=audio.slice();'
                'console.log(JSON.stringify([paused,once,again,jump]));')
        paused, once, again, jump = node(code)
        self.assertEqual(paused, [])
        self.assertEqual([a for a in once if a.startswith('play:')], ['play:/hype/sound/basic/boom.wav'])
        self.assertEqual(once.count('new:/hype/sound/basic/boom.wav'), 1)
        self.assertEqual([a for a in again if a.startswith('play:')], ['play:/hype/sound/basic/boom.wav'] * 2)   # a seek back: it plays again
        self.assertEqual(again.count('new:/hype/sound/basic/boom.wav'), 1)                                     # the Audio is reused
        self.assertEqual(len([a for a in jump if a.startswith('play:')]), 2)                                     # a jump ahead: no burst of sounds

    # ---------- review fix round
    DRAG = ("const canvas={getBoundingClientRect:()=>({left:0,top:0,width:1000,height:48}),setPointerCapture(){}};"
            "const pe=x=>({clientX:x,clientY:20,pointerId:1,preventDefault(){},target:{closest:s=>s.includes('data-hytl')?canvas:null}});"
            "const drag=(a,b)=>{L.pointerdown.forEach(f=>f(pe(a)));L.pointermove.forEach(f=>f(pe(b)));L.pointerup.forEach(f=>f(pe(b)));};")

    def test_first_drag_commits_through_the_editor(self):
        got = node(self.DRAG + 'const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:[{kind:"zoom",at:1.0,dur:.87,sound:null,auto:true,focus:"middle"}],hype_span:10},{});'
                   'const before=[D.scopeProblem(s,"video"),commits.length];drag(105,305);'
                   'console.log(JSON.stringify([before,commits.length,s.hype_cues[0],D.scopeProblem(s,"video"),D.scopeProblem(s,"one")]));')
        before, commits, cue, video, one = got
        self.assertEqual(before, ['', 0])                        # an untouched Hype clip exports to all clips fine
        self.assertEqual(commits, 1)                              # no click in the pane before: still one editor commit
        self.assertEqual((cue['at'], cue['auto']), (3.0, False))
        self.assertIn('Only this clip', video)
        self.assertEqual(one, '')

    def test_multi_clip_scope_refuses_hand_edits(self):
        manual = dict(CUES[1], auto=False)
        got = node(EVENT + 'const run=(settings,fn)=>{const s={caption_style:"hype",captions:true};CUR=s;D.load(s,settings,{});if(fn)fn(s);'
                   'return [D.scopeProblem(s,"video"),D.scopeProblem(s,"creator"),D.scopeProblem(s,"one"),Object.keys(D.changes(s,"video")).sort()];};'
                   'const base={hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10};'
                   'console.log(JSON.stringify([run(base),'
                   'run(base,s=>D.event(ev({dataset:{hydel:"0"}},"click"),s,commit,()=>{})),'
                   'run(base,s=>D.event(ev({dataset:{hy:"endtext"},value:"MY LINE"},"change"),s,commit,()=>{})),'
                   'run(base,s=>D.event(ev({dataset:{hysound:"1"},value:""},"change"),s,commit,()=>{})),'
                   'run({hype:true,hype_cues:' + json.dumps([CUES[0], manual]) + ',hype_span:10}),'
                   'run(base,s=>{s.hype_cues=[s.hype_cues[0],Object.assign({},s.hype_cues[1],{at:3,auto:false})];})]));')
        untouched, deleted, ending, sound, saved_manual, draft = got
        self.assertEqual(untouched[:3], ['', '', ''])
        self.assertEqual(untouched[3], ['hype', 'hype_famous', 'hype_level', 'hype_music'])
        for case in (deleted, ending, sound, draft):
            self.assertIn('Only this clip', case[0])
            self.assertIn('Only this clip', case[1])
            self.assertEqual(case[2], '')
        self.assertEqual(saved_manual[:3], ['', '', ''])          # owner cues saved before: kept in the clip's record anyway

    def test_captions_on_off_restored(self):
        got = node(EVENT + 'const s={caption_style:"karaoke",captions:false};CUR=s;D.load(s,{},{});'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:true},"change"),s,commit,()=>{});const on=[s.captions,s.hype_caps.captions];'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:false},"change"),s,commit,()=>{});'
                   'console.log(JSON.stringify([on,s.captions,s.caption_style]));')
        on, off, style = got
        self.assertEqual(on, [True, False])
        self.assertIs(off, False)
        self.assertEqual(style, 'karaoke')
        hype.settings({'hype_caps': {'caption_style': 'karaoke', 'captions': False}})

    def test_default_sounds_are_real_basics(self):
        got = node('const s={hype:true,hype_famous:false};const kinds=["zoom","shake","flash","speed","whoosh","end"];'
                   'const a=kinds.map(k=>D.defaultSound(s,k)).concat(D.EMOJI.map(e=>D.defaultSound(s,"emoji",e)));'
                   'D.setLibrary({sounds:[{file:"meme/Bruh (meme).wav",name:"Bruh",tags:["laugh"],famous:false}],music:[]});'
                   'const b=kinds.map(k=>D.defaultSound(s,k)).concat(D.EMOJI.map(e=>D.defaultSound(s,"emoji",e)));'
                   'console.log(JSON.stringify([a,b,D.defaultSound(s,"nope")]));')
        unloaded, loaded, none = got
        basics = {f'basic/{n}.wav' for n in hype_sounds.BASICS}
        for f in unloaded:
            self.assertIn(f, basics)
        self.assertEqual(loaded[-6], 'meme/Bruh (meme).wav')       # 😂: laugh from the library first
        for f in loaded[:6] + loaded[-5:]:
            self.assertIn(f, basics | {'meme/Bruh (meme).wav'})
        self.assertIsNone(none)

    def test_placement_keeps_cues_edited_while_it_ran(self):
        got = node(EVENT + 'globalThis.REPLY=' + json.dumps(PLACED) + ';const s={caption_style:"karaoke",captions:true};CUR=s;D.load(s,{},{});'
                   'D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:true},"change"),s,commit,()=>{});'
                   'D.paint({save(){},restore(){},scale(){},fillRect(){},fillText(){},measureText(){return {width:10};}},s,3.6,540,960,false);'
                   'D.event(ev({dataset:{hyadd:"shake"}},"click"),s,commit,()=>{});'
                   'later(()=>console.log(JSON.stringify(s.hype_cues.map(c=>[c.kind,c.at,c.auto]))));')
        self.assertEqual(got, [['zoom', 1.2, True], ['shake', 3.6, False], ['flash', 6.0, True], ['zoom', 11.5, True]])

    def test_sounds_stop_on_pause_and_load(self):
        got = node(REC_CTX + 'const st={hype:true,captions:false,hype_cues:[{kind:"zoom",at:2.0,dur:.87,sound:"basic/boom.wav",auto:true,focus:"middle"}],hype_span:10};'
                   'CUR=st;D.load(st,st,{});const p=(vt,on)=>D.paint(rec,st,vt,540,960,on);p(1.9,true);p(2.1,true);const a=audio.length;'
                   'p(2.2,false);const paused=audio.slice(a);p(2.3,false);const still=audio.length;D.load(st,st,{});'
                   'console.log(JSON.stringify([paused,still-a,audio.slice(still)]));')
        paused, n, loaded = got
        self.assertEqual(paused, ['pause:/hype/sound/basic/boom.wav'])
        self.assertEqual(n, 1)                                     # a paused preview does not pause again every frame
        self.assertEqual(loaded, ['pause:/hype/sound/basic/boom.wav'])

    def test_library_failure_backs_off(self):
        got = node('let n=0;ctx.fetch=async u=>{n++;throw new Error("down");};const st={hype:true};D.load(st,st,{});'
                   'D.pane(st,{});setTimeout(()=>{D.pane(st,{});D.pane(st,{});setTimeout(()=>console.log(JSON.stringify(n)),30);},30);')
        self.assertEqual(got, 1)

    def test_sound_names_agree_with_the_library(self):
        import tempfile
        for ok in ('meme/Bruh (meme).wav', 'basic/boom.wav', 'meme pack/vine-boom_2.mp3', "meme/Oh no! It's #1 & done.WAV", 'meme/a..b.wav'):
            self.assertEqual(hype.cue({'kind': 'zoom', 'at': 1, 'sound': ok})['sound'], ok)
        for bad in ('../x.wav', 'x.wav', 'a/b/c.wav', 'meme/.hidden.wav', '.meme/x.wav', 'meme/..', '../meme.wav', 'meme/x.exe', 'C:/x.wav',
                    '/meme/x.wav', 'meme\\x.wav', ' /x.wav', 'meme/x\n.wav', 'm:e/x.wav'):
            with self.assertRaises(ValueError, msg=bad):
                hype.cue({'kind': 'zoom', 'at': 1, 'sound': bad})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'sounds' / 'meme'
            folder.mkdir(parents=True)
            names = ['Bruh (meme).wav', 'wait..what.wav', 'ok.wav', 'zero​width.wav']      # the last is not printable
            for name in names:
                (folder / name).write_bytes(b'RIFF')
            (folder / 'sounds.json').write_text(json.dumps([{'file': n, 'name': n} for n in names]), encoding='utf-8')
            files = [e['file'] for e in hype_sounds.library(tmp)]
        self.assertEqual(files, ['meme/Bruh (meme).wav', 'meme/ok.wav', 'meme/wait..what.wav'])
        for f in files:
            hype.settings({'hype': True, 'hype_cues': [{'kind': 'zoom', 'at': 1, 'sound': f}]})

    def test_hooks_present(self):
        editor = (ROOT / 'editor.js').read_text(encoding='utf-8')
        for hook in ('HypeDraw.transform(', 'HypeDraw.scopeProblem(', 'HypeDraw.paint(', 'HypeDraw.pane(', 'HypeDraw.load(', 'HypeDraw.changes(', 'HypeDraw.styleChanges(',
                     "['hype', 'Hype']", 'window.EditorApi'):
            self.assertIn(hook, editor)
        self.assertEqual(editor.count('HypeDraw.event('), 2)
        tabs = next(l for l in editor.splitlines() if "$('ed-tabs').innerHTML" in l)      # the caption preset list also has a 'hype' entry
        self.assertLess(tabs.index("['effects', 'Effects']"), tabs.index("['hype', 'Hype']"))
        self.assertLess(editor.index('HeadDraw.load('), editor.index('HypeDraw.load('))
        self.assertLess(editor.index('HypeDraw.transform('), editor.index('HeadDraw.paint('))
        self.assertLess(editor.index('HeadDraw.paint('), editor.index('HypeDraw.paint('))
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertRegex(index, r'/assets/headdraw\.js\?v=20261129-hd3" defer></script><script src="/assets/hypedraw\.js\?v=20261130-hy\w+" defer></script>')
        self.assertRegex(index, r'/assets/editor\.js\?v=20261130-hy\w+"')
        app = (ROOT / 'app.py').read_text(encoding='utf-8')
        allow = next(line for line in app.splitlines() if "'editor.js','editor.css'" in line)
        self.assertIn("'hypedraw.js'", allow)
        self.assertIn('!hypedraw.js', (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())
        for name in ('hypedraw.js', 'editor.js'):
            out = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)

        self.assertIn('if (!p) { if (!capPresets) loadCapPresets(); return false; }', editor)     # M4: says when nothing happened
        self.assertIn('onPresets', editor)

    STAGE2 = [{'at': 2.0, 'dur': 1.5, 'text': 'GOES QUIET'}, {'at': 8.0, 'dur': 1.5, 'text': 'STARTS RECORDING'}]

    def test_stage_edits(self):
        snap = 'r.push(JSON.parse(JSON.stringify(s.hype_stage)));'
        got = node(EVENT + 'const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10,hype_stage:' + json.dumps(self.STAGE2) + '},{});'
                   'const r=[],pane0=D.pane(s,{}),scope0=D.scopeProblem(s,"video");'
                   'D.event(ev({dataset:{hystage:"0"},type:"text",value:"  he is *so* gone {x}  "},"change"),s,commit,()=>{});' + snap +
                   'D.event(ev({dataset:{hystnudge:"0:1"}},"click"),s,commit,()=>{});' + snap +
                   'D.event(ev({dataset:{hystnudge:"0:-1"}},"click"),s,commit,()=>{});D.event(ev({dataset:{hystnudge:"0:-1"}},"click"),s,commit,()=>{});' + snap +
                   'for(let k=0;k<5;k++)D.event(ev({dataset:{hystnudge:"1:1"}},"click"),s,commit,()=>{});' + snap +
                   'const sent=D.changes(s),scope1=D.scopeProblem(s,"video"),pane1=D.pane(s,{});'
                   'D.event(ev({dataset:{hystage:"1"},type:"text",value:"   "},"change"),s,commit,()=>{});' + snap +
                   'D.event(ev({dataset:{hystdel:"0"}},"click"),s,commit,()=>{});' + snap +
                   'let n=0;const counting=f=>{n++;f();};D.event(ev({dataset:{hystage:"0"},type:"text",value:"x"},"change"),s,counting,()=>{});'
                   'console.log(JSON.stringify({r,pane0,pane1,sent,scope0,scope1,n,after:D.pane(s,{})}));')
        r = got['r']
        self.assertEqual(r[0][0]['text'], 'he is so gone (x)')         # no asterisks, braces made safe, spaces collapsed
        self.assertEqual(r[0][1], self.STAGE2[1])
        self.assertAlmostEqual(r[1][0]['at'], 2.25)
        self.assertAlmostEqual(r[2][0]['at'], 1.75)
        self.assertAlmostEqual(r[3][1]['at'], 8.5)                     # never past the clip's end (10 s - 1.5 s)
        self.assertEqual(len(r[4]), 1)                                 # a cleared line goes
        self.assertEqual(r[5], [])                                     # ✕
        self.assertEqual(got['n'], 0)                                  # nothing left to edit: no commit
        for text in ('Stage directions', 'data-hystage="0"', 'value="GOES QUIET"', 'data-hystnudge="0:-1"', 'data-hystnudge="1:1"',
                     'data-hystdel="1"', '0.25 s earlier', '0:02.0'):
            self.assertIn(text, got['pane0'])
        self.assertIn('value="he is so gone (x)"', got['pane1'])
        self.assertNotIn('Stage directions', got['after'])             # none left: the section goes
        self.assertEqual(got['sent']['hype_stage'], [{'at': 1.75, 'dur': 1.5, 'text': 'he is so gone (x)'},
                                                     {'at': 8.5, 'dur': 1.5, 'text': 'STARTS RECORDING'}])
        hs = hype.settings(got['sent'])                                # the server accepts the edited text
        self.assertEqual(hs['hype_stage'][0]['text'], 'he is so gone (x)')
        self.assertEqual(got['scope0'], '')
        self.assertIn('Only this clip', got['scope1'])                 # stage edits belong to this clip

    def test_stage_edits_commit_through_the_editor(self):
        got = node(EVENT + 'const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:[],hype_span:10,hype_stage:' + json.dumps(self.STAGE2) + '},{});'
                   'D.event(ev({dataset:{hystnudge:"0:1"}},"click"),s,ctx.window.EditorApi.commit,()=>{});'
                   'D.event(ev({dataset:{hystage:"1"},value:"NEW"},"change"),s,ctx.window.EditorApi.commit,()=>{});'
                   'D.event(ev({dataset:{hystdel:"0"}},"click"),s,ctx.window.EditorApi.commit,()=>{});'
                   'console.log(JSON.stringify({commits:commits.length,stage:s.hype_stage}));')
        self.assertEqual(got['commits'], 3)                            # one undo step each
        self.assertEqual(got['stage'], [{'at': 8.0, 'dur': 1.5, 'text': 'NEW'}])

    def test_stage_preview_upper_case(self):
        got = node(REC_CTX + 'const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:[],hype_span:10,hype_stage:[{at:2,dur:1.5,text:"goes quiet"}]},{});'
                   'D.paint(rec,s,2.5,540,960,false);console.log(JSON.stringify(texts()));')
        self.assertIn('*GOES QUIET*', got)

    def test_cut_places_stage_and_span_again(self):
        got = node(REC_CTX + EVENT + 'const s={caption_style:"hype",captions:true,pieces:[{start:0,end:10}]};CUR=s;'
                   'D.load(s,{hype:true,hype_cues:' + json.dumps(CUES) + ',hype_span:10,hype_stage:' + json.dumps(self.STAGE2) + '},{});'
                   'const before=D.changes(s);s.pieces=[{start:0,end:4},{start:6,end:10}];const same=D.changes(s);'
                   's.pieces=[{start:0.5,end:10}];const cut=D.changes(s),pane=D.pane(s,{});'
                   'D.paint(rec,s,2.5,540,960,false);const drawn=texts();s.pieces=[{start:0,end:10}];'
                   'console.log(JSON.stringify({before,same,cut,pane,drawn,back:D.changes(s)}));')
        self.assertIn('hype_stage', got['before'])
        self.assertEqual(got['before']['hype_span'], 10)
        for key in ('cut', 'same'):              # a cut (or moved pieces with the same length): the server places both again
            self.assertNotIn('hype_stage', got[key])
            self.assertNotIn('hype_span', got[key])
            self.assertEqual(len(got[key]['hype_cues']), 2)            # the cues still go: owner cues are kept, auto ones re-placed
        self.assertIn('placed again for the new cut', got['pane'])
        self.assertNotIn('data-hystage', got['pane'])
        self.assertFalse([t for t in got['drawn'] if 'GOES QUIET' in str(t)])
        self.assertIn('hype_stage', got['back'])                        # undone: the saved times are right again
        hype.settings(got['cut'])

    def test_multi_clip_scope_leaves_hype_caps_out(self):
        got = node('const s={caption_style:"hype",captions:true};CUR=s;'
                   'D.load(s,{hype:true,hype_caps:{caption_style:"gta",captions:true},hype_cues:[],hype_span:10},{});'
                   'console.log(JSON.stringify([D.changes(s,"video"),D.changes(s,"creator"),D.changes(s,"one"),D.changes(s),D.styleChanges(s)]));')
        video, creator, one, plain, style = got
        self.assertNotIn('hype_caps', video)
        self.assertNotIn('hype_caps', creator)
        self.assertEqual(one['hype_caps'], {'caption_style': 'gta', 'captions': True})
        self.assertEqual(plain['hype_caps'], {'caption_style': 'gta', 'captions': True})
        self.assertIn('hype_caps', style)                               # a creator style still saves them for its next clips

    def test_editor_presets_not_loaded_switches_once_they_arrive(self):
        code = (EVENT + 'let READY=false;const waiters=[];ctx.window.EditorApi.applyPreset=n=>{presets.push(n);if(!READY)return false;'
                'if(n==="hype"&&CUR){CUR.caption_style="hype";}return true;};ctx.window.EditorApi.onPresets=f=>waiters.push(f);'
                'const on=s=>D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:true},"change"),s,commit,()=>{});'
                'const off=s=>D.event(ev({dataset:{hy:"on"},type:"checkbox",checked:false},"change"),s,commit,()=>{});'
                'const run=()=>{const w=waiters.splice(0);w.forEach(x=>x());return w.length;};')
        got = node(code + 'const s={caption_style:"karaoke",captions:true};CUR=s;D.load(s,{},{});on(s);'
                   'const note1=D.pane(s,{}),caps=JSON.parse(JSON.stringify(s.hype_caps)),style1=s.caption_style;READY=true;const ran=run();'
                   'const note2=D.pane(s,{}),style2=s.caption_style,p1=presets.slice();'
                   'presets.length=0;READY=false;const t={caption_style:"karaoke",captions:true};CUR=t;D.load(t,{},{});on(t);off(t);READY=true;run();'
                   'const p2=presets.slice(),style3=t.caption_style;'
                   'presets.length=0;READY=false;const u={caption_style:"karaoke",captions:true};CUR=u;D.load(u,{},{});on(u);run();'
                   'console.log(JSON.stringify({note1,caps,style1,ran,note2,style2,p1,p2,style3,note3:D.pane(u,{}),p3:presets}));')
        self.assertIn('Captions will switch to Hype once the caption styles load.', got['note1'])
        self.assertNotIn('Captions switched to Hype', got['note1'])
        self.assertEqual(got['caps'], {'caption_style': 'karaoke', 'captions': True})
        self.assertEqual(got['style1'], 'karaoke')
        self.assertEqual(got['ran'], 1)
        self.assertEqual(got['p1'], ['hype', 'hype'])                   # once more when they arrived
        self.assertEqual(got['style2'], 'hype')
        self.assertIn('Captions switched to Hype.', got['note2'])
        self.assertEqual(got['p2'], ['hype'])       # switched off before they arrived (hype_caps restored, no preset): no retry
        self.assertEqual(got['style3'], 'karaoke')
        self.assertEqual(got['p3'], ['hype', 'hype'])
        self.assertIn('could not be loaded, so your captions stay as they are', got['note3'])
        self.assertNotIn('Captions switched to Hype', got['note3'])


FIELDS = ("const calls=[];const ins={};for(const k of ['hy-on','hy-level','hy-famous','hy-music','hy-caps'])ins[k]={value:''};"
          "ctx.document.getElementById=id=>ins[id]||null;let SNAP={caption_style:'karaoke'};"
          "ctx.window.captionLook={snapshot(){calls.push('snapshot');return SNAP;},applyPreset(n){calls.push('apply:'+n);return true;},"
          "restore(c){calls.push('restore:'+JSON.stringify(c));return true;}};const F=ctx.window.HypeFields;"
          "const click=v=>F.rbEvent({closest:s=>s==='[data-hyrb]'?{dataset:{hyrb:v}}:null});")


@unittest.skipUnless(os.path.exists(NODE) or shutil.which('node'), 'node is not installed')
class HypeFieldsJs(unittest.TestCase):
    def test_hype_fields(self):
        r = node(FIELDS + "const off=F();click('on');const on=F();click('level:max');const mx=F();"
                 "F.load({hype:true,hype_level:'light'});const ld=F();F.load({});"
                 "console.log(JSON.stringify({off,on,mx:mx.hype_level,ld,cleared:F(),other:click('zzz'),none:F.rbEvent({closest:()=>null})}))")
        self.assertEqual(r['off'], {'hype': False})
        self.assertEqual(r['on'], {'hype': True, 'hype_level': 'medium', 'hype_famous': False, 'hype_music': 'auto',
                                   'hype_caps': {'caption_style': 'karaoke'}})
        hype.settings(r['on'])
        self.assertEqual(r['mx'], 'max')
        self.assertEqual((r['ld']['hype'], r['ld']['hype_level']), (True, 'light'))
        self.assertEqual(r['cleared'], {'hype': False})
        self.assertTrue(r['other'])
        self.assertFalse(r['none'])

    def test_switch_calls_captions(self):
        r = node(FIELDS + "SNAP={caption_style:'bold',caption_color:'#FF0000',captions:true};click('on');const a=calls.slice();calls.length=0;click('on');const b=calls.slice();"
                 "calls.length=0;ins['hy-on'].value='true';ins['hy-caps'].value='';click('on');"
                 "console.log(JSON.stringify({a,b,c:calls,on:F()}))")
        self.assertEqual(r['a'], ['snapshot', 'apply:hype'])
        self.assertEqual(r['b'], ['restore:' + json.dumps({'caption_style': 'bold', 'caption_color': '#FF0000', 'captions': True}, separators=(',', ':'))])
        self.assertEqual(r['c'], ['apply:karaoke'])
        self.assertEqual(r['on'], {'hype': False})

    def test_presets_not_loaded_retries_when_they_arrive(self):
        r = node(FIELDS + "let READY=false;const subs=[];ctx.window.captionLook.applyPreset=n=>{calls.push('apply:'+n);return READY;};"
                 "ctx.window.captionLook.onChange=f=>subs.push(f);click('on');const note1=F.rbPane();const early=calls.slice();subs.forEach(f=>f());const still=calls.length;"
                 "READY=true;subs.forEach(f=>f());const applied=calls.slice();const note2=F.rbPane();subs.forEach(f=>f());const once=calls.length;"
                 "click('on');calls.length=0;READY=false;click('on');READY=true;click('on');const offAt=calls.length;subs.forEach(f=>f());"
                 "console.log(JSON.stringify({note1,early,still,applied,note2,once,subs:subs.length,after:calls.length-offAt,on:F()}))")
        self.assertEqual(r['early'], ['snapshot', 'apply:hype'])
        self.assertNotIn('Captions switched', r['note1'])
        self.assertIn('once the caption styles load', r['note1'])
        self.assertEqual(r['still'], 3)                       # a change before the presets arrive: tried again, still waiting
        self.assertEqual(r['applied'], ['snapshot', 'apply:hype', 'apply:hype', 'apply:hype'])
        self.assertIn('Captions switched to Hype', r['note2'])
        self.assertEqual(r['once'], 4)                        # applied: no more retries
        self.assertEqual(r['subs'], 1)
        self.assertEqual(r['after'], 0)                       # Hype went off again before the presets arrived: nothing applied

    def test_rb_pane(self):
        r = node(FIELDS + "const off=F.rbPane();click('on');const on=F.rbPane();console.log(JSON.stringify({off,on}))")
        self.assertIn('Hype edit', r['off'])
        self.assertNotIn('Medium', r['off'])
        self.assertRegex(r['on'], r'class="rb-chip on" data-hyrb="level:medium"')
        for text in ('Light', 'Max', 'Captions switched to Hype'):
            self.assertIn(text, r['on'])

    def test_wiring_present(self):
        text = lambda n: (ROOT / n).read_text(encoding='utf-8')
        extras = text('extras.js')
        for line in ('if (window.HypeFields) Object.assign(o, window.HypeFields());', 'if (window.HypeFields) Object.assign(s, window.HypeFields());',
                     'if (window.HypeFields) window.HypeFields.load(s);', 'snapshot:', 'restore:'):
            self.assertIn(line, extras)
        right = text('right-bar.js')
        self.assertIn('HypeFields.rbPane(', right)
        self.assertIn('HypeFields.rbEvent(', right)
        self.assertIn('Hype edit (', text('creator-style.js'))
        index = text('index.html')
        for name in ('hypedraw', 'extras', 'right-bar', 'creator-style'):
            self.assertRegex(index, r'/assets/' + name + r'\.js\?v=20261130-hy\w+')
        for name in ('hypedraw.js', 'extras.js', 'right-bar.js', 'creator-style.js'):
            out = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)




if __name__ == '__main__':
    unittest.main()
