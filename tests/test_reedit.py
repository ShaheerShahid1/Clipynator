"""Run: python -m unittest discover -s tests -v. No network, models or GPU required."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from fastapi import FastAPI, HTTPException
from reedit import attach, orphaned_copies
from layouts import CATALOG, geometry, text_positions

class SavedClipEdits(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data=Path(self.temp.name);self.state={};self.submitted=[];self.gate=None
        self.app=FastAPI()
        for i,name in enumerate(('a','b','c')):
            (self.data/(name+'source.mp4')).write_bytes(b'local source placeholder')
            settings={'id':name+'source','start':i*10,'end':i*10+5,'layout':'stack',
                'top':.32,'cam':{'x':.8,'y':0,'w':.2,'h':.3},'game':{'x':0,'y':0,'w':.8,'h':1},
                'captions':True,'caption_style':'gta','caption_y':1450,'title':name,
                'source_url':'https://www.youtube.com/watch?v=example' if name!='c' else 'other',
                'words':[{'start':0,'end':1,'text':name}]}
            record={'source':name+'source','settings':settings,'result':{'status':'done','caption_words':1}}
            (self.data/(name+'.json')).write_text(json.dumps(record))
            (self.data/(name+'.mp4')).write_bytes(b'previous export')
        def save(job,fields):self.state[job]={**self.state.get(job,{}),**copy.deepcopy(fields)}
        def export(settings):
            if self.gate:self.gate.wait(3)      # a slow render, so a second Apply can arrive while this one runs
            self.submitted.append(copy.deepcopy(settings));job='new'+str(len(self.submitted))
            result={'status':'done','file':job,'srt':'/text/'+job+'/srt'}
            (self.data/(job+'.json')).write_text(json.dumps({'source':settings['id'],'settings':settings,'result':result}))
            self.state[job]=result
            return {'job':job}
        attach(self.app,self.data,self.state,lambda p:{'w':1280,'h':720,'duration':100},export,save)
        self.endpoints={route.path:route.endpoint for route in self.app.routes}

    def wait(self,job):
        deadline=time.monotonic()+3
        while self.state[job]['status']=='running' and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(self.state[job]['status'],'done',self.state[job])

    def test_video_wide_edit_keeps_distinct_words_and_ranges(self):
        result=self.endpoints['/clips/reedit']({'file':'a','scope':'video','changes':{'layout':'circle','caption_style':'clean'},
            'words':[{'start':0,'end':1,'text':'edited a'}]})
        self.wait(result['job'])
        self.assertEqual(len(self.submitted),2)
        by_title={s['title']:s for s in self.submitted}
        self.assertEqual(by_title['a']['words'][0]['text'],'edited a')
        self.assertEqual(by_title['b']['words'][0]['text'],'b')
        self.assertEqual(by_title['a']['start'],0)
        self.assertEqual(by_title['b']['start'],10)
        self.assertTrue(all(s['layout']=='circle' for s in self.submitted))
        self.assertTrue((self.data/'a.mp4').exists())
        self.assertIn('superseded_by',json.loads((self.data/'a.json').read_text()))
        self.assertNotIn('superseded_by',json.loads((self.data/'c.json').read_text()))

    def test_creator_wide_edit_changes_every_clip_of_that_creator(self):
        # a and b: one video of acie; c: another acie video found by its channel name; nothing else
        for name,up in (('a','acie'),('b','acie'),('c','Acie')):
            rec=json.loads((self.data/(name+'.json')).read_text());rec['settings']['uploader']=up
            (self.data/(name+'.json')).write_text(json.dumps(rec))
        (self.data/'creators.store').write_text(json.dumps([{'id':'k1','platform':'twitch','ref':'acie','name':'acie',
            'url':'https://twitch.tv/acie','display_name':'Acie'}]))
        info=self.endpoints['/clips/{file}/edit']('a')
        self.assertEqual((info['creator']['name'],info['creator']['clips']),('Acie',3))
        result=self.endpoints['/clips/reedit']({'file':'a','scope':'creator','changes':{'caption_style':'clean'}})
        self.wait(result['job'])
        self.assertEqual(sorted(s['title'] for s in self.submitted),['a','b','c'])
        self.assertTrue(all(s['caption_style']=='clean' for s in self.submitted))

    def test_creator_scope_needs_a_saved_creator(self):
        with self.assertRaises(HTTPException):
            self.endpoints['/clips/reedit']({'file':'a','scope':'creator','changes':{'caption_style':'clean'}})

    def test_second_apply_while_the_first_runs_is_refused(self):
        # an Apply clicked again before the first finished re-edited the same clips twice: every clip got duplicated
        self.gate=threading.Event()
        first=self.endpoints['/clips/reedit']({'file':'a','scope':'video','changes':{'layout':'circle'}})
        with self.assertRaises(HTTPException) as caught:
            self.endpoints['/clips/reedit']({'file':'b','scope':'video','changes':{'layout':'blur'}})
        self.assertEqual(caught.exception.status_code,409)
        self.gate.set();self.wait(first['job'])
        self.assertEqual(len(self.submitted),2)
        again=self.endpoints['/clips/reedit']({'file':'a','scope':'video','changes':{'layout':'blur'}})     # free again once done
        self.wait(again['job'])
        self.assertEqual(len(self.submitted),4)

    def test_orphaned_copy_from_a_double_apply_is_hidden(self):
        for name,parent in (('x1','a'),('x2','a')):        # two re-edits of 'a'; 'a' points at the second one
            (self.data/(name+'.json')).write_text(json.dumps({'source':'asource','settings':{'revision_of':parent},'result':{'status':'done'}}))
        rec=json.loads((self.data/'a.json').read_text());rec['superseded_by']='x2';(self.data/'a.json').write_text(json.dumps(rec))
        self.assertEqual(orphaned_copies(self.data),{'x1'})

    def test_invalid_batch_fails_before_any_export(self):
        with self.assertRaises(HTTPException) as caught:
            self.endpoints['/clips/reedit']({'file':'a','files':['a','b'],'changes':{'layout':'missing'}})
        self.assertEqual(caught.exception.status_code,400)
        self.assertEqual(self.submitted,[])

    def test_missing_source_does_not_download(self):
        (self.data/'asource.mp4').unlink()
        with self.assertRaises(HTTPException) as caught:
            self.endpoints['/clips/{file}/edit']('a')
        self.assertEqual(caught.exception.status_code,409)
        self.assertEqual(self.submitted,[])

    def hype_record(self,name,**extra):
        rec=json.loads((self.data/(name+'.json')).read_text());rec['settings'].update(extra)
        (self.data/(name+'.json')).write_text(json.dumps(rec))

    CUES=[{'kind':'zoom','at':.5,'dur':.87,'sound':None,'focus':'middle','auto':False},     # before the new start: dropped
          {'kind':'shake','at':2.0,'dur':.4,'sound':None,'auto':False},                     # 2.0 -> 1.0
          {'kind':'flash','at':3.0,'dur':.15,'sound':None,'color':'#FFFFFF','auto':True},    # automatic: placed again later
          {'kind':'whoosh','at':4.0,'dur':.4,'sound':None,'auto':False},                    # 4.0 -> 3.0
          {'kind':'zoom','at':4.6,'dur':.87,'sound':None,'focus':'middle','auto':False}]    # 3.6: at/after the new 3.5 s end

    def test_trim_moves_owner_cues_and_drops_the_stage(self):
        self.hype_record('a',hype=True,hype_cues=self.CUES,hype_span=5.0,hype_stage=[{'at':4.0,'dur':1.0,'text':'GOES QUIET'}],
                         hype_ai={'emoji':{},'stage':['GOES QUIET'],'chat':[]})
        result=self.endpoints['/clips/reedit']({'file':'a','changes':{},'trim':{'start':1,'end':4.5}})
        self.wait(result['job'])
        got=self.submitted[0]
        self.assertNotIn('hype_span',got)
        self.assertNotIn('hype_stage',got)          # resolve places it again from hype_ai.stage, away from the speech
        self.assertEqual(got['hype_ai']['stage'],['GOES QUIET'])
        self.assertEqual([(c['kind'],c['at'],c['auto']) for c in got['hype_cues']],[('shake',1.0,False),('flash',3.0,True),('whoosh',3.0,False)])
        self.assertEqual(got['words'],[])           # the only word (0-1 s) is cut off, as before
        import hype
        hype.settings(got)          # still valid Hype settings

    def test_trim_earlier_start_moves_cues_later(self):
        self.hype_record('b',hype=True,hype_cues=[{'kind':'shake','at':1.0,'dur':.4,'sound':None,'auto':False}],hype_span=5.0)
        result=self.endpoints['/clips/reedit']({'file':'b','changes':{},'trim':{'start':8,'end':15}})     # b starts at 10
        self.wait(result['job'])
        self.assertEqual([c['at'] for c in self.submitted[0]['hype_cues']],[3.0])

    def test_pieces_drop_the_stage_too(self):
        import sys
        from unittest import mock
        fake=type(sys)('segments');fake.validate=lambda pieces,duration:[(1.0,3.0),(5.0,7.0)];fake.build=lambda data,origin,pieces:'asource'
        self.hype_record('a',hype=True,hype_cues=self.CUES,hype_span=5.0,hype_stage=[{'at':4.0,'dur':1.0,'text':'GOES QUIET'}])
        with mock.patch.dict(sys.modules,{'segments':fake}):
            result=self.endpoints['/clips/reedit']({'file':'a','changes':{},'segments':[{'start':1,'end':3},{'start':5,'end':7}]})
        self.wait(result['job'])
        got=self.submitted[0]
        self.assertNotIn('hype_span',got)
        self.assertNotIn('hype_stage',got)
        self.assertEqual(len(got['hype_cues']),len(self.CUES))

    def test_hype_off_clip_untouched_by_the_stage_pop(self):
        result=self.endpoints['/clips/reedit']({'file':'a','changes':{},'trim':{'start':1,'end':4.5}})
        self.wait(result['job'])
        self.assertFalse(any(k.startswith('hype') for k in self.submitted[0]))

    def multi_hype(self,sent):
        self.hype_record('b',hype=True,hype_caps={'caption_style':'clean','captions':True},caption_style='hype')
        result=self.endpoints['/clips/reedit']({'file':'a','scope':'video','changes':{'hype':True,'caption_style':'hype',**sent}})
        self.wait(result['job'])
        return {s['title']:s for s in self.submitted}

    def test_multi_clip_hype_keeps_each_clips_own_captions(self):
        by=self.multi_hype({})          # the Editor leaves hype_caps out for "This video" / "This creator"
        self.assertEqual(by['b']['hype_caps'],{'caption_style':'clean','captions':True})
        self.assertEqual(by['a']['hype_caps'],{'caption_style':'gta','captions':True})     # switched on now: its own from before

    def test_multi_clip_hype_caps_sent_belong_to_the_anchor_only(self):
        by=self.multi_hype({'hype_caps':{'caption_style':'karaoke'}})          # an older page still sends them
        self.assertEqual(by['b']['hype_caps'],{'caption_style':'clean','captions':True})
        self.assertEqual(by['a']['hype_caps'],{'caption_style':'karaoke'})

    def test_no_hype_caps_without_hype(self):
        result=self.endpoints['/clips/reedit']({'file':'a','scope':'video','changes':{'caption_style':'clean'}})
        self.wait(result['job'])
        self.assertFalse(any('hype_caps' in s for s in self.submitted))

    def test_all_layouts_have_bounded_geometry_and_safe_text(self):
        self.assertEqual(len(CATALOG),11)
        for name,_,_ in CATALOG:
            for size in (.2,.32,.5):
                for layer in geometry(name,size)['layers']:
                    self.assertGreater(layer['w'],0);self.assertGreater(layer['h'],0)
                    self.assertLessEqual(layer['x']+layer['w'],1080)
                    self.assertLessEqual(layer['y']+layer['h'],1920)
        self.assertGreater(text_positions('circle')['hook_y'],400)
        self.assertLess(text_positions('bottom')['caption_y'],1450)

if __name__=='__main__':unittest.main()
