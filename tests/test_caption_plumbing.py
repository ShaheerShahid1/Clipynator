import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI, HTTPException

import caption_look
import creators
import reedit


class ReeditKeys(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.data=Path(self.temp.name);self.state={};self.submitted=[]
        (self.data/'asource.mp4').write_bytes(b'x')
        settings={'id':'asource','start':0,'end':5,'layout':'stack','top':.32,'cam':{'x':.8,'y':0,'w':.2,'h':.3},'game':{'x':0,'y':0,'w':.8,'h':1},
                  'captions':True,'caption_style':'gta','caption_y':1450,'title':'a','words':[{'start':0,'end':1,'text':'a'}]}
        (self.data/'a.json').write_text(json.dumps({'source':'asource','settings':settings,'result':{'status':'done'}}))
        (self.data/'a.mp4').write_bytes(b'x')
        app=FastAPI()
        def save(job,fields):self.state[job]={**self.state.get(job,{}),**fields}
        def export(settings):
            self.submitted.append(dict(settings));job='new'+str(len(self.submitted))
            result={'status':'done','file':job}
            (self.data/(job+'.json')).write_text(json.dumps({'source':settings['id'],'settings':settings,'result':result}))
            self.state[job]=result
            return {'job':job}
        reedit.attach(app,self.data,self.state,lambda p:{'w':1280,'h':720,'duration':100},export,save)
        self.reedit={r.path:r.endpoint for r in app.routes}['/clips/reedit']

    def wait(self,job):
        import time
        end=time.monotonic()+3
        while self.state[job]['status']=='running' and time.monotonic()<end:time.sleep(.01)

    def test_reedit_accepts_new_keys(self):
        result=self.reedit({'file':'a','changes':{'caption_shadow':'soft'}})
        self.wait(result['job'])
        self.assertEqual(self.submitted[0]['caption_shadow'],'soft')
        with self.assertRaises(HTTPException) as ctx:self.reedit({'file':'a','changes':{'caption_shadow':'glow'}})
        self.assertEqual(ctx.exception.status_code,400)
        self.assertIn('Caption shadow',ctx.exception.detail)

    def test_trim_only_reedit_keeps_old_look(self):
        result=self.reedit({'file':'a','trim':{'start':0,'end':4.5}})
        self.wait(result['job'])
        self.assertTrue(self.submitted)
        for key in caption_look.KEYS:self.assertNotIn(key,self.submitted[0])


class CreatorKeys(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)
        (self.d/'creators.store').write_text(json.dumps([{'id':'k1','platform':'twitch','ref':'acie','name':'acie','url':'https://twitch.tv/acie','auto':False}]))
        app=FastAPI()
        with mock.patch.object(creators.threading,'Thread'):creators.attach(app,self.d,{},lambda *a:'s')
        self.layout={r.path:r.endpoint for r in app.routes}['/creators/{cid}/layout']

    def test_creator_opts_keep_new_keys(self):
        self.layout('k1',{'caption_bg':'line'})
        self.assertEqual(json.loads((self.d/'creators.store').read_text())[0]['opts']['caption_bg'],'line')

    def test_creator_opts_reject_bad_value(self):
        with self.assertRaises(HTTPException) as ctx:self.layout('k1',{'caption_bg':'box'})
        self.assertEqual(ctx.exception.status_code,400)


class NewClipDefaults(unittest.TestCase):
    def test_live_body_defaults_shadow_off(self):
        self.assertEqual(caption_look.new_clip_defaults({'layout':'blur'})['caption_shadow'],'off')
        self.assertEqual(caption_look.new_clip_defaults({'caption_shadow':'soft'})['caption_shadow'],'soft')
        self.assertEqual(caption_look.new_clip_defaults({'caption_shadow':''})['caption_shadow'],'off')
        opts={'a':1};caption_look.new_clip_defaults(opts);self.assertNotIn('caption_shadow',opts)

    def test_creator_style_saved_before_caption_look_keeps_its_shadow(self):
        # spec: creator styles saved before the caption look controls keep their shadow until re-saved
        self.assertNotIn('caption_shadow',caption_look.new_clip_defaults({},creator=True))
        self.assertEqual(caption_look.new_clip_defaults({'caption_shadow':'','caption_bg':''},creator=True),{'caption_shadow':'','caption_bg':''})
        # saved with the new controls: used as they are, 'off' only filled in when the shadow is missing
        self.assertEqual(caption_look.new_clip_defaults({'caption_bg':'line'},creator=True),{'caption_bg':'line','caption_shadow':'off'})
        self.assertEqual(caption_look.new_clip_defaults({'caption_shadow':'hard','caption_hl':'pill'},creator=True),{'caption_shadow':'hard','caption_hl':'pill'})
        # no creator (Create-page live start, Make): the 'off' default stays
        self.assertEqual(caption_look.new_clip_defaults({},creator=False)['caption_shadow'],'off')
        opts={'caption_bg':'line'};caption_look.new_clip_defaults(opts,creator=True);self.assertEqual(opts,{'caption_bg':'line'})

    def test_live_render_passes_the_creator(self):
        import ast
        src=(Path(__file__).resolve().parent.parent/'app.py').read_text(encoding='utf-8')
        fn=next(n for n in ast.walk(ast.parse(src)) if isinstance(n,ast.FunctionDef) and n.name=='live_render')
        calls=[c for c in ast.walk(fn) if isinstance(c,ast.Call) and getattr(c.func,'attr','')=='new_clip_defaults']
        self.assertEqual(len(calls),1)
        self.assertEqual([k.arg for k in calls[0].keywords],['creator'])


if __name__=='__main__':unittest.main()
