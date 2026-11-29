"""framedraw.js (Editor Frame tab + preview): its geometry is an exact port of layouts.geometry, and editor.js is hooked up."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import frames  # noqa: E402
import layouts  # noqa: E402

NODE = shutil.which('node') or 'C:/Program Files/nodejs/node.exe'
PRELUDE = ("const fs=require('fs'),vm=require('vm');const ctx={window:{},document:{}};vm.createContext(ctx);"
           "vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);const F=ctx.window.FrameDraw;")
SIZES = ((1080, 1920), (1080, 1080), (1920, 1080), (1080, 1350), (1080, 1440))
TOPS = (.2, .32, .37, .5)


def node(code):
    out = subprocess.run([NODE, '-e', PRELUDE + code, str(ROOT / 'framedraw.js')], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(os.path.exists(NODE) or shutil.which('node'), 'node is not installed')
class FrameDrawJs(unittest.TestCase):
    def test_geometry_matches_python(self):
        names = [n for n, _, _ in layouts.CATALOG]
        cases = [(n, t, w, h, c) for n in names for t in TOPS for w, h in SIZES for c in (False, True)]
        got = node('const cases=' + json.dumps(cases) + ';console.log(JSON.stringify(cases.map(c=>F.geometry(...c))));')
        for case, js in zip(cases, got):
            self.assertEqual(js, layouts.geometry(*case), case)

    def test_keys_and_defaults_mirror_python(self):
        got = node('console.log(JSON.stringify({keys:F.KEYS,defaults:F.DEFAULTS}));')
        self.assertEqual(tuple(got['keys']), frames.KEYS)
        for key, value in frames.DEFAULTS.items():
            self.assertEqual(got['defaults'][key], value, key)

    def test_changes(self):
        got = node('console.log(JSON.stringify([F.changes({}),F.changes({layout:"stack"}),'
                   'F.changes(Object.assign({},F.DEFAULTS,{frame_style:"neon",frame_glow:"7"})),F.changes({frame_style:"ring"})]));')
        self.assertEqual(got[0], {})
        self.assertEqual(got[1], {})
        self.assertEqual(set(got[2]), set(frames.KEYS))
        self.assertEqual(got[2]['frame_style'], 'neon')
        self.assertEqual(got[2]['frame_glow'], 7)
        self.assertEqual(set(got[3]), set(frames.KEYS))
        self.assertEqual(got[3]['frame_c1'], '#39F3FF')
        # what the editor sends must pass the server's validation
        self.assertEqual(frames.settings(got[2])['frame_glow'], 7)
        self.assertIsNotNone(frames.settings(got[3]))

    def test_load_copies_only_saved_keys(self):
        got = node('const a={},b={};F.load(a,{layout:"stack"},{});F.load(b,{frame_style:"gold",frame_glow:9,frame_live:true},{});'
                   'console.log(JSON.stringify([a,b]));')
        self.assertEqual(got[0], {})
        self.assertEqual(got[1], {'frame_style': 'gold', 'frame_glow': 9, 'frame_live': True})

    def test_event_picks_style(self):
        code = ('function ev(attrs,type){const el={type:attrs.type||"",checked:attrs.checked,value:attrs.value,dataset:attrs.dataset||{},'
                'closest(s){if(s.includes("fr-pane"))return {};if(s.includes("data-frs")&&this.dataset.frs!==undefined)return this;'
                'if(s.includes("data-frpair")&&this.dataset.frpair!==undefined)return this;if(s.includes("data-frk")&&this.dataset.frk!==undefined)return this;return null;}};'
                'return {type,target:el};}'
                'const st={layout:"stack"};const commit=f=>f();F.load(st,{},{creator:{name:"Foltyn"}});'
                'const r1=F.event(ev({dataset:{frs:"live"}},"click"),st,commit);'
                'F.event(ev({dataset:{frk:"frame_thickness"},type:"range",value:"7"},"change"),st,commit);'
                'F.event(ev({dataset:{frpair:"#ff5b2e,#ffb020"}},"click"),st,commit);'
                'F.event(ev({dataset:{frk:"frame_name_pos"},type:"checkbox",checked:true},"change"),st,commit);'
                'console.log(JSON.stringify([r1,st]));')
        handled, st = node(code)
        self.assertTrue(handled)
        self.assertEqual(st['frame_style'], 'live')
        self.assertTrue(st['frame_live'])
        self.assertEqual(st['frame_thickness'], 7)
        self.assertEqual(st['frame_name_text'], 'Foltyn')
        self.assertEqual((st['frame_c1'], st['frame_c2']), ('#FF5B2E', '#FFB020'))
        self.assertEqual(st['frame_name_pos'], 'corner')
        self.assertIsNotNone(frames.settings(st))

    def test_pane_lists_every_look(self):
        html = node('console.log(JSON.stringify(F.pane({layout:"stack",frame_style:"neon",frame_c1:"#39F3FF"},{creator:{name:"Foltyn"}})));')
        for name in ('Neon pulse', 'Spinning ring', 'HUD', 'Sticker', 'Glass card', 'Live', 'Glitch', 'Gold shimmer', 'Duotone', 'None',
                     'Thickness', 'Glow', 'Roundness', 'Speed', 'LIVE pill', 'in the corner', 'placeholder="Foltyn"'):
            self.assertIn(name, html)
        note = node('console.log(JSON.stringify(F.pane({layout:"blur"},{})));')
        self.assertIn('Frames need a layout with a facecam', note)

    def test_hooks_present(self):
        editor = (ROOT / 'editor.js').read_text(encoding='utf-8')
        self.assertIn('FrameDraw.paint(', editor)
        self.assertIn('FrameDraw.pane(', editor)
        self.assertEqual(editor.count('FrameDraw.event('), 2)
        self.assertEqual(editor.count('FrameDraw.changes('), 2)
        self.assertIn('FrameDraw.load(', editor)
        self.assertIn("['frame', 'Frame']", editor)
        self.assertIn('/assets/framedraw.js', (ROOT / 'index.html').read_text(encoding='utf-8'))
        app = (ROOT / 'app.py').read_text(encoding='utf-8')
        allow = next(line for line in app.splitlines() if "'editor.js','editor.css'" in line)
        self.assertIn("'framedraw.js'", allow)

    def test_frame_fields_carry_and_load(self):
        stub = ('const els={};["fr-style","fr-c1","fr-c2"].forEach(i=>els[i]={value:i==="fr-style"?"none":"#000000"});'
                'ctx.document.getElementById=i=>els[i]||null;const FF=ctx.window.FrameFields;')
        got = node(stub + 'const a=FF();FF.load({});const b=FF();FF.load({frame_style:"gold",frame_thickness:7});'
                   'const c=FF(),pick=els["fr-style"].value;els["fr-style"].value="none";const d=FF();'
                   'console.log(JSON.stringify([a,b,c,pick,d]));')
        self.assertEqual(got[0], {})
        self.assertEqual(got[1], {})
        self.assertEqual(set(got[2]), set(frames.KEYS))
        self.assertEqual((got[2]['frame_style'], got[2]['frame_thickness']), ('gold', 7))
        self.assertEqual(got[3], 'gold')
        self.assertEqual(got[4], {'frame_style': 'none'})
        self.assertIsNotNone(frames.settings(got[2]))
        self.assertEqual(node('console.log(JSON.stringify(typeof ctx.window.FrameFields()))'.replace('ctx.window.FrameFields()', 'ctx.window.FrameFields()')), 'object')

    def test_frame_field_hooks_present(self):
        extras = (ROOT / 'extras.js').read_text(encoding='utf-8')
        self.assertIn('if (window.FrameFields) Object.assign(o, window.FrameFields());', extras)
        self.assertIn('if (window.FrameFields) window.FrameFields.load(s);', extras)
        self.assertIn("' frame'", (ROOT / 'creator-style.js').read_text(encoding='utf-8'))

    def test_scripts_parse(self):
        for name in ('framedraw.js', 'editor.js', 'extras.js', 'creator-style.js'):
            out = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == '__main__':
    unittest.main()
