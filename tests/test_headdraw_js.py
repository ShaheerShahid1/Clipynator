"""headdraw.js (Editor Heading tab + preview): its motion, positions and text rules are exact ports of headings.py / hooks.py,
what it sends passes headings.settings, and editor.js is hooked up."""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import headings  # noqa: E402
import hooks  # noqa: E402
import layouts  # noqa: E402

NODE = shutil.which('node') or 'C:/Program Files/nodejs/node.exe'
PRELUDE = ("const fs=require('fs'),vm=require('vm');const ctx={window:{},document:{}};vm.createContext(ctx);"
           "for(const f of FILES)vm.runInContext(fs.readFileSync(f,'utf8'),ctx);"
           "const D=ctx.window.HeadDraw,F=ctx.window.FrameDraw;")
# a 2D context that records fill() / fillText() calls (with globalAlpha / shadowBlur at that moment)
REC_CTX = ("const calls=[];const rec=new Proxy({globalAlpha:1,shadowBlur:0},{get(t,k){if(k in t)return t[k];"
           "return (...a)=>{if(k==='fill'||k==='fillText')calls.push([k,a[0],t.globalAlpha,t.shadowBlur]);"
           "return {width:10,addColorStop(){}};};},set(t,k,v){t[k]=v;return true;}});"
           "const texts=()=>calls.filter(c=>c[0]==='fillText').map(c=>c[1]);")
# a fake event: target with a dataset, inside .hd-pane; closest('[data-x]') finds itself when it has data-x
EVENT = ("function ev(attrs,type){const el={type:attrs.type||'',checked:attrs.checked,value:attrs.value,dataset:attrs.dataset||{},"
         "closest(s){if(s.includes('hd-pane'))return {};const m=/\\[data-([a-z]+)\\]/.exec(s);"
         "if(m&&this.dataset[m[1]]!==undefined)return this;return null;}};return {type,target:el};}"
         "const commit=f=>f();")
TEXT = 'Granny chases me in GTA VI?!'
SAMPLES = (TEXT, 'Granny chased me through all of GTA VI and I lost every time', 'I LOST 3 KEYS', 'the and of', '',
           'Granny 🎮 GTA!', 'café ñ', 'दादी GTA', 'Привет мир', '中文', 'a\u00a0b\u2003c\x1cd\x85e\ufeffx', 'Win ²x ① now',
           '©\ufe0f ‼\ufe0f ™\ufe0f test', '👨\u200d👩\u200d👧 family', '  lots   of\t\tspace  ', 'x' * 70, 'y' * 55 + ' abcd more',
           'Granny chases me in GTA VI and then she chases me again today', 'ÉCOLE École', 'ΟΔΟΣ word', 'mix3d w0rds')
KEYS_TO_TRY = ('', 'granny', 'gta!', 'xyz', 'GTA', '3', 'école', '  ', '{}')


def node(code):
    files = json.dumps([str(ROOT / 'framedraw.js'), str(ROOT / 'headdraw.js')])
    out = subprocess.run([NODE, '-'], input='const FILES=' + files + ';' + PRELUDE + code, capture_output=True, text=True,
                         encoding='utf-8', timeout=120)      # the script on stdin: the cases are too long for a command line
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(os.path.exists(NODE) or shutil.which('node'), 'node is not installed')
class HeadDrawJs(unittest.TestCase):
    def test_keys_mirror_python(self):
        got = node('console.log(JSON.stringify({k:D.KEYS,d:D.DEFAULTS,n:D.NEW,c:D.CLASSIC,f:D.FALLBACK,'
                   'names:D.NEW.concat(D.CLASSIC).map(D.lookName)}));')
        self.assertEqual(tuple(got['k']), headings.KEYS)
        self.assertEqual(got['d'], headings.DEFAULTS)
        self.assertEqual(tuple(got['n']), headings.NEW_LOOKS)
        self.assertEqual(tuple(got['c']), headings.OLD_LOOKS)
        self.assertEqual(got['f'], headings.FALLBACK)
        self.assertEqual(got['names'], ['Impact (better)', 'Highlighter', 'Glass card', 'Outlined pop', 'Two-line split',
                                        'Breaking strip', 'Gradient', 'Speech bubble', 'Impact', 'Neon', 'Banner', 'Box'])

    def test_motion_matches_python(self):
        ts = [round(n * .01, 10) for n in range(121)]
        cases = [(e, t, i) for e in headings.ENTRANCES for t in ts for i in range(4)]
        got = node('const cases=' + json.dumps(cases) + ';console.log(JSON.stringify(cases.map(([e,t,i])=>[D.wordMotion(e,t,i),'
                   'D.blockMotion(e,t)]).concat([' + ','.join(f'D.entranceSeconds("{e}",{n})' for e in headings.ENTRANCES
                                                       for n in (1, 6)) + '])));')
        for (e, t, i), (wm, bm) in zip(cases, got):
            for js, py in ((wm, headings.word_motion(e, t, i)), (bm, headings.block_motion(e, t))):
                self.assertEqual(len(js), len(py), (e, t, i))
                for a, b in zip(js, py):
                    self.assertAlmostEqual(a, b, delta=1e-6, msg=(e, t, i))
        seconds = got[len(cases):]
        self.assertEqual(seconds, [headings.entrance_seconds(e, n) for e in headings.ENTRANCES for n in (1, 6)])
        self.assertAlmostEqual(node('console.log(JSON.stringify(D.bezier(.2,1.6,.4,1,.37)))'), headings.bezier(.2, 1.6, .4, 1, .37),
                               delta=1e-12)

    def test_positions_match_python(self):
        cases = [(name, W, H, top, pos, box) for name, _, _ in layouts.CATALOG for W, H in layouts.ASPECTS.values()
                 for top in (.2, .32, .5) for pos in headings.POSITIONS for box in (120, 400)]
        got = node('const cases=' + json.dumps(cases) + ';console.log(JSON.stringify(cases.map(([n,W,H,top,pos,box])=>{'
                   'const hy=D.hookY(n,top,W,H);return [hy,D.topY(pos,n,D.camLayer(n,top,W,H),W,H,box,hy)];})));')
        for (name, W, H, top, pos, box), (hy, y) in zip(cases, got):
            py_hy = layouts.text_positions(name, top, 1450, W, H)['hook_y']
            self.assertEqual(hy, py_hy, (name, W, H, top))
            cam = headings.cam_layer(name, top, W, H)
            self.assertEqual(y, headings.top_y(pos, name, cam, W, H, box, py_hy), (name, W, H, top, pos, box))

    def test_text_rules_match_python(self):
        got = node('const S=' + json.dumps(SAMPLES) + ',K=' + json.dumps(KEYS_TO_TRY) + ';console.log(JSON.stringify(S.map(s=>{'
                   'const words=D.clean(s).split(" ").filter(Boolean),up=words.map(w=>w.toUpperCase());'
                   'return {clean:D.clean(s),drawable:D.drawable(s),keyword:D.keyword([s]),keyword2:D.keyword(s.split(" ").length>2?'
                   '[s.split(" ").slice(0,2).join(" "),s.split(" ").slice(2).join(" ")]:[s]),'
                   'acc:K.map(k=>D.accentIndex(words,k).sort()),accUp:K.map(k=>D.accentIndex(up,k).sort())};})));')
        for s, js in zip(SAMPLES, got):
            self.assertEqual(js['clean'], headings.clean(s), s)
            self.assertEqual(js['drawable'], headings.drawable(s), s)
            self.assertEqual(js['keyword'], list(hooks.keyword([s])) if hooks.keyword([s]) else None, s)
            parts = s.split(' ')
            lines = [' '.join(parts[:2]), ' '.join(parts[2:])] if len(parts) > 2 else [s]
            self.assertEqual(js['keyword2'], list(hooks.keyword(lines)) if hooks.keyword(lines) else None, s)
            words = headings.clean(s).split()
            for key, acc, acc_up in zip(KEYS_TO_TRY, js['acc'], js['accUp']):
                self.assertEqual(acc, sorted(headings.accent_index(words, key)), (s, key))
                self.assertEqual(acc_up, sorted(headings.accent_index([w.upper() for w in words], key)), (s, key))

    def test_changes(self):
        got = node('const a={hook_style:"impact"};D.load(a,{hook_style:"impact"},{});const untouched=D.changes(a);'
                   'const b={hook_style:"impact"};D.load(b,{hook_style:"impact"},{});' + EVENT +
                   'D.event(ev({dataset:{hds:"glass"}},"click"),b,commit,()=>{});const glass=D.changes(b);'
                   'const c={hook_style:"box"};D.load(c,{hook_style:"box"},{});D.event(ev({dataset:{hdk:"hook_duration"},type:"range",value:"5"},"change"),c,commit,()=>{});'
                   'const dur=D.changes(c);'
                   'const d={hook_style:"impact"};D.load(d,{hook_style:"impact",hook_in:"wipe",hook_c1:"#123456"},{});const had=D.changes(d);'
                   'console.log(JSON.stringify([untouched,glass,dur,had,b.hook_duration]));')
        untouched, glass, dur, had, duration = got
        self.assertEqual(untouched, {})
        self.assertEqual(set(glass), set(headings.KEYS))
        self.assertEqual(headings.settings({'hook_style': 'glass', **glass}), {'hook_style': 'glass', **headings.DEFAULTS})
        self.assertEqual(dur, {'hook_duration': 5})
        self.assertEqual(hooks.settings({'hook_style': 'box', **dur})[0], 5)
        self.assertEqual(set(had), set(headings.KEYS))          # the clip had new keys: they are kept (normalised)
        self.assertEqual((had['hook_in'], had['hook_c1']), ('wipe', '#123456'))
        self.assertIsNone(headings.settings({'hook_style': 'impact', **had}))
        self.assertEqual(duration, 8)

    def test_event_picks_look(self):
        got = node(EVENT + 'const st={hook_style:"impact",hook:"Granny chases me"};D.load(st,{hook_style:"impact"},{});'
                   'const r=D.event(ev({dataset:{hds:"news"}},"click"),st,commit,()=>{});const news=Object.assign({},st);'
                   'D.event(ev({dataset:{hdk:"hook_size"},type:"range",value:"1.25"},"change"),st,commit,()=>{});'
                   'D.event(ev({dataset:{hdk:"hook_c1"},type:"color",value:"#abcdef"},"change"),st,commit,()=>{});'
                   'D.event(ev({dataset:{hdk:"hook_in",hdv:"drop"}},"click"),st,commit,()=>{});'
                   'D.event(ev({dataset:{hdk:"hook_key"},type:"text",value:"  {GTA}  "},"change"),st,commit,()=>{});'
                   'D.event(ev({dataset:{hds:"box"}},"click"),st,commit,()=>{});'
                   'const out=D.event({type:"click",target:{closest(){return null;}}},st,commit,()=>{});'
                   'console.log(JSON.stringify([r,news,st,out]));')
        handled, news, st, outside = got
        self.assertTrue(handled)
        self.assertFalse(outside)
        self.assertEqual(news['hook_style'], 'news')
        for key, value in headings.DEFAULTS.items():
            self.assertEqual(news[key], value, key)
        self.assertEqual(st['hook_size'], 1.25)
        self.assertEqual(st['hook_c1'], '#ABCDEF')
        self.assertEqual(st['hook_in'], 'drop')
        self.assertEqual(st['hook_key'], headings.settings({'hook_style': 'glass', 'hook_key': '  {GTA}  '})['hook_key'])
        self.assertEqual(st['hook_style'], 'box')
        self.assertEqual({k: st[k] for k in headings.KEYS}, {**headings.DEFAULTS, 'hook_size': 1.25, 'hook_c1': '#ABCDEF',
                                                             'hook_in': 'drop', 'hook_key': '(GTA)'})

    def test_pane_lists_everything(self):
        html = node('const st={hook_style:"glass",hook:"Granny chases me",hook_enabled:true};D.load(st,{},{});'
                    'console.log(JSON.stringify(D.pane(st,{})));')
        for text in ('hd-pane', 'Opening heading', 'maxlength="65"', 'Impact (better)', 'Highlighter', 'Glass card', 'Outlined pop',
                     'Two-line split', 'Breaking strip', 'Gradient', 'Speech bubble', 'Classic (no animation)', 'Impact', 'Neon', 'Banner',
                     'Box', 'Pop word by word', 'Slide up', 'Drop in', 'Zoom punch', 'Wipe', 'Type on', 'Under the facecam', 'Middle',
                     'Over the facecam', 'Key word', 'placeholder="Automatic"', 'gets the accent colour', 'Colours', 'type="color"',
                     'Size', 'min="0.7"', 'max="1.4"', 'step="0.05"', '1.00×', 'Stays on screen', 'min="2"', 'max="15"', '8 s'):
            self.assertIn(text, html)
        self.assertEqual(html.count('data-hdtile='), 12)
        self.assertEqual(html.count('data-hds='), 12)
        self.assertIn('hd-tile on" data-hds="glass"', html)
        classic = node('const st={hook_style:"impact",hook:"Granny chases me",hook_enabled:true};D.load(st,{hook_duration:24},{});'
                       'console.log(JSON.stringify(D.pane(st,{})));')
        self.assertIn('Pick one of the new looks', classic)
        self.assertNotIn('Zoom punch', classic)
        self.assertNotIn('Key word', classic)
        self.assertIn('Stays on screen', classic)
        self.assertIn('max="24"', classic)                      # the clip's own longer duration stays reachable
        self.assertIn('24 s', classic)

    def test_pane_notes(self):
        got = node('const a={hook_style:"glass",hook:"Granny chases me",hook_key:"xyz"};D.load(a,{},{});'
                   'const b={hook_style:"glass",hook:"दादी GTA"};D.load(b,{},{});'
                   'const c={hook_style:"glass",hook:"Granny chases me",hook_key:"granny"};D.load(c,{},{});'
                   'console.log(JSON.stringify([D.pane(a,{}),D.pane(b,{}),D.pane(c,{})]));')
        self.assertIn('That word is not in the heading.', got[0])
        self.assertIn("This heading has letters the new looks can't draw, so it uses the classic look.", got[1])
        self.assertNotIn('not in the heading', got[2])
        self.assertNotIn('classic look.', got[2])

    def test_paint(self):
        code = (REC_CTX + 'const run=(st,settings,vt)=>{calls.length=0;D.load(st,settings||{},{});D.paint(rec,st,vt,540,960);return texts();};'
                'const glass={layout:"stack",top:.32,hook:"Granny chases me",hook_enabled:true,hook_style:"glass"};'
                'console.log(JSON.stringify([run(Object.assign({},glass),{},1),run(Object.assign({},glass),{hook_duration:8},8.5),'
                'run(Object.assign({},glass,{hook_enabled:false}),{},1),'
                'run({layout:"stack",top:.32,hook:"Granny chases me",hook_enabled:true,hook_style:"impact"},{},1),'
                'run(Object.assign({},glass,{hook_style:"gradient",hook_in:"type"}),{},.05),'
                'run(Object.assign({},glass,{hook:"दादी GTA"}),{},1),'
                'run(Object.assign({},glass,{hook:""}),{},1),'
                'run(Object.assign({},glass),{template:"card"},1)].concat(D.NEW.map(l=>run(Object.assign({},glass,{hook_style:l}),{},3)))));')
        got = node(code)
        glass, late, off, classic, typing, fallback, empty, card = got[:8]
        self.assertIn('Granny', ''.join(glass))
        self.assertEqual(late, [])
        self.assertEqual(off, [])
        self.assertTrue(any('GRANNY' in t for t in classic), classic)
        self.assertNotIn('GRANNY', ''.join(typing))            # type on: no word yet at 0.05 s
        self.assertTrue(any('दादी' in t for t in fallback), fallback)
        self.assertEqual(empty, [])
        self.assertEqual(card, [])                               # a social-card template replaces the heading
        for look, texts in zip(headings.NEW_LOOKS, got[8:]):
            joined = ''.join(texts)
            self.assertTrue('GRANNY' in joined or 'Granny' in joined, (look, texts))

    def test_draw_heading_and_classic_never_throw(self):
        code = (REC_CTX + 'const out=[];for(const l of D.NEW)for(const e of ["pop","slide","drop","punch","wipe","type"])'
                'for(const t of [0,.1,.3,2])for(const s of ["Granny chases me in GTA VI?!","x","🎮","©️ ‼️ hi","A"+"B".repeat(40)+" word"]){'
                'calls.length=0;D.drawHeading(rec,Object.assign({},D.DEFAULTS,{hook_style:l,hook_in:e,hook_size:1.4}),s,t,1080,1920,"stack",.32);out.push(calls.length);}'
                'for(const l of D.CLASSIC)D.drawClassic(rec,l,"Granny chases me in GTA VI?!",1080,1920,300);'
                'console.log(JSON.stringify(out.length));')
        self.assertEqual(node(code), 8 * 6 * 4 * 5)

    def test_hooks_present(self):
        editor = (ROOT / 'editor.js').read_text(encoding='utf-8')
        self.assertIn('HeadDraw.paint(', editor)
        self.assertIn('HeadDraw.pane(', editor)
        self.assertIn('HeadDraw.load(', editor)
        self.assertEqual(editor.count('HeadDraw.event('), 2)
        self.assertEqual(editor.count('HeadDraw.changes('), 2)
        self.assertIn("['heading', 'Heading']", editor)
        self.assertLess(editor.index("['captions', 'Captions']"), editor.index("['heading', 'Heading']"))
        self.assertNotIn('data-hook="', editor)
        self.assertNotIn('const HOOKS', editor)
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<script src="/assets/framedraw.js?v=20261129-fr6" defer></script><script src="/assets/headdraw.js?v=20261129-hd3" defer></script>', index)
        self.assertRegex(index, r'/assets/editor\.js\?v=(20261129-sz1|20261130-hy[\w]+)"')      # or a later Hype bump
        app = (ROOT / 'app.py').read_text(encoding='utf-8')
        allow = next(line for line in app.splitlines() if "'editor.js','editor.css'" in line)
        self.assertIn("'headdraw.js'", allow)
        self.assertIn('!headdraw.js', (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())
        for name in ('headdraw.js', 'editor.js'):
            out = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)

    # ---------- preview fixes (ruling R11)
    def test_classic_held_at_start_is_visible(self):
        got = node(REC_CTX + 'const st={layout:"stack",top:.32,hook:"Granny chases me",hook_enabled:true,hook_style:"impact"};'
                   'D.load(st,{},{});D.paint(rec,st,0,540,960);'
                   'console.log(JSON.stringify(calls.filter(c=>c[0]==="fillText"&&/GRANNY/.test(c[1])).map(c=>c[2])));')
        self.assertTrue(got)
        self.assertTrue(all(a == 1 for a in got), got)          # a classic clip opened at 0:00 shows its heading

    def test_live_override_draws_the_finished_heading(self):
        code = ('const L={};const c2={window:{},document:{addEventListener(t,f){(L[t]=L[t]||[]).push(f);}}};vm.createContext(c2);'
                'for(const f of FILES)vm.runInContext(fs.readFileSync(f,"utf8"),c2);const D2=c2.window.HeadDraw;' + REC_CTX +
                'const st={layout:"stack",top:.32,hook:"Granny chases me",hook_enabled:true,hook_style:"glass",hook_in:"type"};D2.load(st,{},{});'
                'const run=()=>{calls.length=0;D2.paint(rec,st,.05,540,960);return texts().join(" ");};const before=run();'
                'const tg={type:"range",value:"1.2",dataset:{hdk:"hook_size"},closest(s){return s.indexOf("data-hdk")>=0&&s.indexOf("hd-pane")>=0?this:null;}};'
                '(L.input||[]).forEach(f=>f({target:tg}));const during=run();console.log(JSON.stringify([before,during]));')
        before, during = node(code)
        self.assertNotIn('Granny', before)                       # type on at 0.05 s: no word yet
        self.assertIn('Granny', during)                          # dragging Size: the finished heading

    def test_measuring_uses_the_drawing_kerning(self):
        code = ('const seen=[];const kc=new Proxy({globalAlpha:1,shadowBlur:0,fontKerning:"normal"},{get(t,k){if(k in t)return t[k];'
                'return (...a)=>{if(k==="measureText")seen.push(t.fontKerning);return {width:10,addColorStop(){}};};},set(t,k,v){t[k]=v;return true;}});'
                'D.drawClassic(kc,"impact","Kerning test words",1080,1920,300);kc.fontKerning="normal";'
                'D.drawHeading(kc,Object.assign({},D.DEFAULTS,{hook_style:"glass"}),"Granny chases me",99,1080,1920,"stack",.32);'
                'console.log(JSON.stringify([seen.length,[...new Set(seen)]]));')
        n, kerning = node(code)
        self.assertGreater(n, 0)
        self.assertEqual(kerning, ['none'])

    # ---------- Create clips: the #hook-style select, hidden heading inputs, right bar and page preview
    FIELDS = ('const els={};["hook-style","hd-in","hd-pos","hd-key","hd-c1","hd-c2","hd-size"].forEach(i=>els[i]={value:i==="hook-style"?"impact":""});'
              'ctx.document.getElementById=i=>els[i]||null;const HF=ctx.window.HeadFields;')

    def test_head_fields(self):
        got = node(self.FIELDS + 'const a=HF();HF.load({hook_style:"glass",hook_in:"drop"});els["hook-style"].value="glass";const b=HF();'
                   'els["hook-style"].value="box";const c=HF();HF.load({});els["hook-style"].value="impact";const d=HF();'
                   'HF.load({hook_style:"news",hook_c2:"#abcdef",hook_size:1.25,hook_key:"gta"});els["hook-style"].value="news";const e=HF();'
                   'console.log(JSON.stringify([a,b,c,d,e]));')
        a, b, c, d, e = got
        self.assertEqual(a, {})
        self.assertEqual(b, {**headings.DEFAULTS, 'hook_in': 'drop'})
        self.assertEqual(headings.settings({'hook_style': 'glass', **b}), {'hook_style': 'glass', **headings.DEFAULTS, 'hook_in': 'drop'})
        self.assertEqual(c, {'hook_in': 'drop'})                 # a classic look carries the loaded keys unchanged
        self.assertEqual(d, {})
        self.assertEqual(e, {**headings.DEFAULTS, 'hook_c2': '#ABCDEF', 'hook_size': 1.25, 'hook_key': 'gta'})
        self.assertEqual(headings.settings({'hook_style': 'news', **e}), {'hook_style': 'news', **e})

    def test_rb_pane(self):
        got = node(self.FIELDS + 'HF.load({});els["hook-style"].value="glass";const g=HF.rbPane();els["hook-style"].value="impact";'
                   'const i=HF.rbPane();els["hook-style"].value="gradient";const gr=HF.rbPane();'
                   'ctx.document.getElementById=()=>null;console.log(JSON.stringify([g,i,gr,HF.rbPane()]));')
        glass, impact, gradient, none = got
        self.assertIn('hd-tile on" data-hdrb="look:glass"', glass)
        self.assertEqual(glass.count('data-hdrb="look:'), 12)
        self.assertEqual(glass.count('data-hdtile='), 12)
        for text in ('Zoom punch', 'Under the facecam', 'Over the facecam', 'rb-chip on" data-hdrb="in:pop"', 'rb-chip on" data-hdrb="pos:under_cam"',
                     'data-hdrbcol="hd-c1"', 'Classic (no animation)'):
            self.assertIn(text, glass)
        self.assertNotIn('data-hdrbcol="hd-c2"', glass)         # glass uses one colour: no picker that changes nothing
        self.assertEqual(gradient.count('data-hdrbcol='), 2)
        self.assertIn('Pick one of the new looks', impact)
        self.assertIn('hd-tile on" data-hdrb="look:impact"', impact)
        self.assertNotIn('Zoom punch', impact)
        self.assertNotIn('data-hdrbcol', impact)
        self.assertEqual(none, '')

    def test_split_key_hint_checks_only_the_label(self):
        code = ('const run=(k,look)=>{try{return D.pane({hook:"ONE TWO THREE FOUR",hook_style:look,hook_key:k,hook_in:"pop",hook_pos:"under_cam"},{}).includes("not in the heading");}'
                'catch(e){return String(e);}};console.log(JSON.stringify([run("one","split"),run("four","split"),run("one","glass"),run("zzz","split")]));')
        self.assertEqual(node(code), [True, False, False, True])

    def test_composer_and_backing_wiring(self):
        composer = (ROOT / 'composer.js').read_text(encoding='utf-8')
        self.assertIn('HeadDraw.lookName(', composer)
        extras = (ROOT / 'extras.js').read_text(encoding='utf-8')
        self.assertIn('backing.hidden=isNew', extras)
        self.assertIn("sel.addEventListener('change',syncBacking)", extras)

    def test_rb_event(self):
        got = node(self.FIELDS + 'HF.load({});const tgt=v=>({dataset:{hdrb:v},closest(s){return s.includes("data-hdrb")?this:null;}});'
                   'const a=HF.rbEvent(tgt("in:drop")),inn=els["hd-in"].value;const b=HF.rbEvent(tgt("look:glass")),look=els["hook-style"].value;'
                   'const p=HF.rbEvent(tgt("pos:middle")),pos=els["hd-pos"].value;const miss=HF.rbEvent({closest(){return null;}});'
                   'const bad=HF.rbEvent(tgt("look:nope")),kept=els["hook-style"].value;'
                   'console.log(JSON.stringify([a,inn,b,look,p,pos,miss,bad,kept,HF()]));')
        a, inn, b, look, p, pos, miss, bad, kept, fields = got
        self.assertEqual((a, inn, b, look, p, pos), (True, 'drop', True, 'glass', True, 'middle'))
        self.assertFalse(miss)
        self.assertTrue(bad)
        self.assertEqual(kept, 'glass')
        self.assertEqual(fields, {**headings.DEFAULTS, 'hook_in': 'drop', 'hook_pos': 'middle'})

    def test_page_preview(self):
        spec = {**layouts.geometry('stack', .32, 1080, 1920), **layouts.text_positions('stack', .32, 1450, 1080, 1920), 'id': 'stack'}
        code = (self.FIELDS + REC_CTX + 'rec.canvas={width:540,height:960};const spec=' + json.dumps(spec) + ';HF.load({});'
                'const run=(look,text,t)=>{calls.length=0;els["hook-style"].value=look;const ok=D.pagePreview(rec,spec,text,t);return [ok,texts().join(" ")];};'
                'const out=[run("glass","Granny chases me",99),run("impact","Granny chases me",99),run("glass","दादी",99),run("glass","",99)];'
                'out.push(run("glass","Granny chases me",-1));'
                'const tgt=v=>({dataset:{hdrb:v},closest(s){return s.includes("data-hdrb")?this:null;}});HF.rbEvent(tgt("in:type"));'
                'out.push(run("glass","Granny chases me",99));console.log(JSON.stringify(out));')
        glass, impact, hindi, empty, before, replay = node(code)
        self.assertTrue(glass[0])
        self.assertIn('Granny', glass[1])
        self.assertEqual(impact, [False, ''])
        self.assertEqual(hindi, [False, ''])
        self.assertEqual(empty, [False, ''])
        self.assertTrue(before[0])
        self.assertNotIn('Granny', before[1])                    # before the clip starts: nothing yet
        self.assertTrue(replay[0])
        self.assertNotIn('Granny', replay[1])                    # picking an entrance replays it from the start

    def test_wiring_present(self):
        extras = (ROOT / 'extras.js').read_text(encoding='utf-8')
        for line in ('if (window.HeadFields) Object.assign(o, window.HeadFields());', 'if (window.HeadFields) window.HeadFields.load(s);',
                     'if (window.HeadFields) Object.assign(s, window.HeadFields());'):
            self.assertIn(line, extras)
        self.assertLess(extras.index('Object.assign(o, window.FrameFields())'), extras.index('Object.assign(o, window.HeadFields())'))
        self.assertLess(extras.index('window.FrameFields.load(s)'), extras.index('window.HeadFields.load(s)'))
        names = node('console.log(JSON.stringify(D.NEW.map(l=>[l,D.lookName(l)])));')
        options = [f"['{look}','{name}']" for look, name in names] + ["['impact','Impact (bold pop)']", "['neon','Neon glow']",
                                                                       "['banner','Banner bar']", "['box','Classic box']"]
        at = [extras.index(o) for o in options]
        self.assertEqual(at, sorted(at))                         # the 8 new looks first, then the classic 4
        self.assertIn("sel.value='impact'", extras)              # the default stays impact
        rb = (ROOT / 'right-bar.js').read_text(encoding='utf-8')
        self.assertIn('HeadFields.rbPane(', rb)
        self.assertIn('HeadFields.rbEvent(', rb)
        self.assertLess(rb.index('HeadFields.rbEvent('), rb.index("t.closest('[data-style]')"))
        self.assertIn('HeadDraw.pagePreview(', (ROOT / 'app.js').read_text(encoding='utf-8'))
        self.assertIn('HeadDraw.pagePreview(', (ROOT / 'capdraw.js').read_text(encoding='utf-8'))   # capdraw replaces app.js hookPreview
        self.assertIn('HeadDraw.lookName(', (ROOT / 'creator-style.js').read_text(encoding='utf-8'))
        self.assertEqual(node('console.log(JSON.stringify(D.lookName("impact2")))'), 'Impact (better)')
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        for name in ('right-bar.js', 'creator-style.js', 'capdraw.js', 'composer.js'):
            self.assertRegex(index, '/assets/' + re.escape(name) + r'\?v=(20261129-hd1|20261130-hy\d+)"')      # or a later Hype bump
        self.assertNotIn('/assets/app.js?v=20261128', index)        # app.js has a newer tag than the headings change (30 Nov: preview copies)
        self.assertRegex(index, r'/assets/extras\.js\?v=(20261129-hd2|20261130-hy\d+)"')
        for name in ('headdraw.js', 'extras.js', 'right-bar.js', 'app.js', 'creator-style.js', 'capdraw.js'):
            out = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == '__main__':
    unittest.main()
