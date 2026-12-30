import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from journal_resume import resume,previous_journal,restore_journals


class ResumeTests(unittest.TestCase):
    def setUp(self):
        names=['GD_Episode06.M_Ep6_RescueRoland','gd_z3_toocloseformissiles.M_TooCloseForMissiles']
        self.seed=dict(mode=2,active=names[1],missions=[
            dict(name=names[0],status=1,index=6,progress=[0]*19),
            dict(name=names[1],status=1,index=0,progress=[0]*8)])
        frame=dict(state=dict(field=1,getter=1),missions=[
            dict(idx=0,status=1,group=6,progress=[0]*19),dict(idx=1,status=1,group=0,progress=[0]*8)])
        self.rows=[dict(deepcopy(frame),phase='empty'),dict(ready=True,bound=True),
                   dict(deepcopy(frame),phase='entry'),dict(deepcopy(frame),phase='poll')]
        self.end=self.rows[-1]['missions']
        self.end[0]['progress'][6]=2
        self.end[1]['group']=2
        self.end[1]['progress'][:2]=[1,1]

    def test_only_observed_progress_in_copy(self):
        before=deepcopy(self.seed)
        out=resume(self.seed,self.rows)
        self.assertEqual(self.seed,before)
        self.assertEqual(out['missions'][0]['progress'][6],2)
        self.assertEqual(out['missions'][1]['index'],2)
        self.assertEqual(out['missions'][1]['progress'][:2],[1,1])

    def test_reject_unverified_or_incomplete_restore(self):
        for rows in ([],self.rows[:2],self.rows[1:],self.rows+[dict(error='error')],self.rows+[{}]*176,
                     self.rows+[dict(self.rows[0],phase='poll')]):
            with self.assertRaises(ValueError):resume(self.seed,rows)
        for idx,key,val in ((0,'status',4),(0,'group',7),(1,'idx',True),
                (1,'group',3),(1,'progress',[0]*8),(1,'progress',[1,1]),(1,'progress',[1,1,1]+[0]*5),
                (0,'progress',[0]*6+[5]+[0]*12),(1,'progress',[True,1]+[0]*6)):
            rows=deepcopy(self.rows)
            rows[-1]['missions'][idx][key]=val
            with self.assertRaises(ValueError):resume(self.seed,rows)

    def test_only_closed_reference_trial(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            name='trial-abcdefgh'
            folder=root/name
            out=folder/'observer'
            out.mkdir(parents=True)
            (folder/'travel.py').write_text('WORLD_SEED = WorldSeed(unrealsdk, INIT_WATCH, '+repr(self.seed)+",'Interlude_P')")
            (out/'mission.jsonl').write_text('\n'.join(map(json.dumps,self.rows)))
            (out/'join.jsonl').write_text('{}')
            for other in (name,'../'+name):
                with self.assertRaises(ValueError):previous_journal(root,other,self.seed)
            (out/'join.jsonl').write_text(json.dumps(dict(join_event='PlayerRemoved',phase='post',players=0)))
            self.assertEqual(previous_journal(root,name,self.seed),resume(self.seed,self.rows))
            with self.assertRaises(ValueError):previous_journal(root,name,dict(self.seed,mode=1))

    def test_verifies_every_link_and_preserves_input(self):
        names=['trial-abcdefgh','trial-ijklmnop']
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            initial=deepcopy(self.seed)
            current=self.seed
            for i,name in enumerate(names):
                folder=root/name
                out=folder/'observer'
                out.mkdir(parents=True)
                (folder/'travel.py').write_text('WORLD_SEED = WorldSeed(unrealsdk, INIT_WATCH, '+repr(current)+",'Interlude_P')")
                (out/'join.jsonl').write_text(json.dumps(dict(join_event='PlayerRemoved',phase='post',players=0)))
                rows=deepcopy(self.rows)
                if i:
                    for row in rows:
                        if 'missions' in row:row['missions']=deepcopy(self.end)
                    rows[-1]['state']=dict(field=0,getter=0)
                    rows[-1]['missions'][0]['progress'][6]=3
                (out/'mission.jsonl').write_text('\n'.join(map(json.dumps,rows)))
                current=resume(current,rows)
            result=restore_journals(root,names,self.seed)
            self.assertEqual(self.seed,initial)
            self.assertEqual(result['active'],initial['missions'][0]['name'])
            self.assertEqual(result['missions'][0]['progress'][6],3)
            for bad in ([],names[::-1],names+names,names[1:]):
                with self.assertRaises(ValueError):restore_journals(root,bad,self.seed)
