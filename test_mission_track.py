import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch, Mock

import lab
import steam_session
from mission_track import MissionTrack, mission_changes
from play_probe import PlayProbe


class MissionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'mission.jsonl'
        self.watch=Obj(start=time.monotonic(),sdk=Obj())
        self.defs=[]
        self.rows=[]
        refs=[]
        for i in range(3):
            name='GD_Test.M_Test'+str(i)
            status=4 if i==0 else 1
            group=object()
            obj=Obj(Class=Obj(Name='MissionDefinition'),ObjectiveSetDefs=[group],ObjectiveDefs=[],
                    _path_name=lambda name=name:name)
            self.defs.append(obj)
            self.rows.append(Obj(MissionDef=obj,ActiveObjectiveSet=group,Status=status,ObjectivesProgress=[0]))
            refs.append(dict(name=name,status=status,index=0,progress=[0]))
        self.seed=Obj(seed=dict(missions=refs,active=refs[1]['name']),locate=lambda t:self.defs)
        self.track=MissionTrack(self.path,self.watch,self.seed)
        self.tracker=Obj(ActiveMission=None,GetActiveMission=lambda:self.tracker.ActiveMission,
                         bDataValidated=True,MissionList=self.rows,
                         GetMissionStatus=lambda m:self.rows[self.defs.index(m)].Status,
                         IsMissionBlocked=lambda m:False,IsMissionFiltered=lambda m:False)

    def test_existing_missions_only(self):
        ok=self.track.valid
        t=self.tracker
        m=self.defs[1]
        self.assertTrue(ok(t,m))
        for x in (None,self.defs[0],Obj(_path_name=lambda:'Unknown')):self.assertFalse(ok(t,x))
        for obj,key,value in ((t,'bDataValidated',False),(t,'IsMissionBlocked',lambda m:True),
                (t,'IsMissionFiltered',lambda m:True),(self.rows[1],'ActiveObjectiveSet',None),
                (self.rows[1],'ActiveObjectiveSet',object()),(self.rows[1],'Status',4)):
            with patch.object(obj,key,value):self.assertFalse(ok(t,m))

    def test_gate_requires_both_readbacks(self):
        ready=steam_session.mission_ready
        rows=[dict(candidate=1,eligible=True),dict(saved=1),dict(retained=dict(field=1,getter=1),ready=True,bound=True)]
        self.assertTrue(ready(rows))
        for r in ([],[None],rows[1:],rows[:-1],rows+[{}],[dict(error='error')]+rows,
                  [dict(candidate=1,eligible=False)]+rows[1:]):
            self.assertFalse(ready(r))
        for value in (None,False,True,'1',2,-1):
            for key in ('field','getter'):
                with patch.dict(rows[-1]['retained'],{key:value}):self.assertFalse(ready(rows))

    def test_requires_projected_campaign(self):
        for opts in ([],['--campaign-guest','--join-flow=selection'],['--join-flow=observe']):
            with patch.object(sys,'argv',['lab.py','.','steam-travel','--mission-track',*opts]):
                with self.assertRaisesRegex(SystemExit,'Mission tracking requires'):lab.main()

    def set_player(self):
        pri=Obj(ExpLevel=51,bSaveGameLoaded=True)
        gri=Obj(MissionTracker=self.tracker,PRIArray=[pri],StartGameState=4,GetCurrPlaythrough=lambda:2)
        game=Obj(StartGameState=4,GameReplicationInfo=gri,Class=Obj(Name='WillowCoopGameInfo'),
                 NumPlayers=1,MaxPlayers=1)
        world=Obj(_path_name=lambda:'Interlude_P.TheWorld',NetMode=1,TimeSeconds=17,
                  PreparingLevelNames=[],Game=game,GRI=gri)
        pc=Obj(WorldInfo=world,PlayerReplicationInfo=pri,bDeleteMe=False,Class=Obj(Name='WillowPlayerController'))
        pri.Owner=pc
        pc.Pawn=Obj(WorldInfo=world,bDeleteMe=False,Controller=pc)
        self.tracker.bNetDirty=self.tracker.bForceNetUpdate=False
        self.watch.guest_counts=dict(ApplyInventorySaveGameData=1,ClientValidateMissionData=1)
        engine=Obj(GamePlayers=[])
        self.watch.sdk.find_object=lambda *args:engine
        self.track.ready=self.track.bound=True
        self.pc=pc
        self.engine=engine
        return pc

    def choose(self,m):
        self.assertIsNone(self.track.request(self.pc,Obj(Mission=m),None,None))

    def test_roundtrip_only_changes_selection(self):
        pc=self.set_player()
        self.track.poll(pc.WorldInfo,self.engine,Obj(done=True))
        self.assertIs(self.tracker.ActiveMission,self.defs[1])
        for i in (2,1,2):
            self.choose(self.defs[i])
            self.assertIs(self.tracker.ActiveMission,self.defs[i])
        self.assertTrue(self.tracker.bNetDirty and self.tracker.bForceNetUpdate)
        self.assertEqual([x.ObjectivesProgress for x in self.rows],[[0],[0],[0]])
        self.assertEqual([x.Status for x in self.rows],[4,1,1])
        self.assertFalse(self.track.ended)
        self.assertEqual(self.track.requests,3)

    def test_no_overwrite_earlier_player_choice(self):
        pc=self.set_player()
        self.choose(self.defs[2])
        self.track.poll(pc.WorldInfo,self.engine,Obj(done=True))
        self.assertIs(self.tracker.ActiveMission,self.defs[2])
        self.choose(self.defs[0])
        self.choose(None)
        self.choose(Obj(_path_name=lambda:'Unknown'))
        self.assertIs(self.tracker.ActiveMission,self.defs[2])

    def test_skips_other_controller_and_bad_state(self):
        pc=self.set_player()
        world=pc.WorldInfo
        for obj,key,value in ((self.engine,'GamePlayers',[1]),(self.track,'bound',False),
              (self.track,'ended',True),(world,'NetMode',2),(pc,'Pawn',None),(pc.Pawn,'bDeleteMe',True),
              (world.Game,'StartGameState',2),(world.GRI,'StartGameState',3),(world.Game,'MaxPlayers',2),
              (pc.PlayerReplicationInfo,'ExpLevel',50),(pc.PlayerReplicationInfo,'bSaveGameLoaded',False),
              (self.watch,'guest_counts',{}),(world,'PreparingLevelNames',['Other'])):
            with patch.object(obj,key,value):self.choose(self.defs[2])
        self.track.request(Obj(WorldInfo=world),Obj(Mission=self.defs[2]),None,None)
        self.assertFalse(self.track.ended)
        self.assertIsNone(self.tracker.ActiveMission)
        self.assertEqual(self.track.requests,0)

    def test_prefer_single_controller_refresh(self):
        pc=self.set_player()
        fn=Obj(_path_name=lambda:'Engine.PlayerController:ForceSingleNetUpdateFor',
               _properties=lambda:[Obj(Name='Target',PropertyFlags=128)])
        pc.ForceSingleNetUpdateFor=Mock(_func=fn)
        self.choose(self.defs[2])
        pc.ForceSingleNetUpdateFor.assert_called_once_with(self.tracker)
        self.assertFalse(self.tracker.bNetDirty)

    def test_final_sample_keeps_last_counter_and_stops_with_logout(self):
        pc=self.set_player()
        self.track.poll(pc.WorldInfo,self.engine,Obj(done=True))
        self.rows[1].ObjectivesProgress=[1]
        self.track.finish(pc.WorldInfo,self.engine)
        self.choose(self.defs[2])
        self.assertIs(self.tracker.ActiveMission,self.defs[1])
        row=json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual(row['phase'],'before_logout')
        self.assertEqual(row['missions'][0]['progress'],[1])

    def test_observe_real_changes_without_modifying_game(self):
        self.track.observe(self.tracker,'empty')
        self.track.observe(self.tracker,'poll')
        self.rows[1].ObjectivesProgress[0]=1
        self.track.observe(self.tracker,'poll')
        data=[json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual([x['missions'][0]['progress'] for x in data],[[0],[1]])
        self.assertEqual(data[1]['changes'],[dict(idx=1,counters=[0],group_changed=False,status_changed=False)])
        self.assertIsNone(self.tracker.ActiveMission)

    def test_selection_and_visibility_are_not_world_progress(self):
        a=dict(idx=15,group=0,status=1,active=[0],progress=[0,0])
        b=dict(idx=12,group=6,status=1,active=[2],progress=[1,1])
        before=dict(state=dict(field=15,getter=15),missions=[a,b])
        after=dict(state=dict(field=12,getter=12),missions=[b,dict(a,active=[])])
        self.assertEqual(mission_changes(before,after),[])
        for item in (dict(a,group=None),dict(a,progress=[]),dict(a,idx=20)):
            self.assertEqual(mission_changes(before,dict(missions=[item])),[])
        delta=mission_changes(before,dict(missions=[dict(a,group=1,progress=[1,0])]))
        self.assertEqual(delta,[dict(idx=15,counters=[0],group_changed=True,status_changed=False)])


class CompletedJournalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'mission.jsonl'
        refs=[dict(name='GD_Test.M_Test'+str(i),status=4) for i in range(287)]
        self.seed=Obj(seed=dict(complete=True,active=None,missions=refs),target='interlude_p',
                      verified=True,accepted=True,recheck=None,stage='retained',locate=Mock())
        self.rows=[Obj(MissionDef=Obj(_path_name=lambda n=r['name']:n,status=4)) for r in refs]
        self.tracker=Obj(ActiveMission=None,GetActiveMission=lambda:None,bDataValidated=True,
                         MissionList=self.rows,GetMissionStatus=lambda m:m.status,SetActiveMission=Mock())
        hooks=Obj(Type=Obj(POST=1,PRE=2,POST_UNCONDITIONAL=3),add_hook=Mock())
        self.watch=Obj(start=time.monotonic(),sdk=Obj(find_all=lambda _:[],hooks=hooks),
                       guest_counts=dict(ApplyInventorySaveGameData=1,ClientValidateMissionData=1))
        self.track=MissionTrack(self.path,self.watch,self.seed)
        self.engine=Obj(GamePlayers=[],DLCManager=Obj(InstalledContent=[1]*36,RejectedContent=[]))
        gri=Obj(MissionTracker=self.tracker,PRIArray=[],StartGameState=2,GetCurrPlaythrough=lambda:2)
        game=Obj(StartGameState=2,GameReplicationInfo=gri,Class=Obj(Name='WillowCoopGameInfo'),
                 NumPlayers=0,MaxPlayers=1)
        self.world=Obj(_path_name=lambda:'Interlude_P.TheWorld',NetMode=1,TimeSeconds=10,
                       PreparingLevelNames=[],StreamingLevels=[1],Game=game,GRI=gri)

    def poll(self):
        self.track.poll(self.world,self.engine,Obj(done=True))

    def logs(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_completed_requires_unique_finished_missions_and_no_selection(self):
        rows=self.seed.seed['missions']
        for values in (dict(active=rows[0]['name']),dict(missions=rows[:-1]),
                       dict(missions=rows[:-1]+rows[:1]),dict(missions=[dict(rows[0],status=1)]+rows[1:])):
            with patch.dict(self.seed.seed,values),self.assertRaises(ValueError):
                MissionTrack(self.path,self.watch,self.seed)

    def test_two_readbacks_then_observe_guest_only(self):
        self.poll()
        self.world.TimeSeconds=13
        self.poll()
        self.assertFalse(self.track.ready)
        self.world.TimeSeconds=14
        self.poll()
        self.assertTrue(self.track.ready)
        expected=dict(field=None,getter=None)
        self.assertEqual([{k:v for k,v in x.items() if k!='t'} for x in self.logs()],
            [dict(before=expected,saved=None,complete=True),
             dict(retained=expected,ready=True,bound=False,complete=True)])
        self.assertFalse(self.track.bind())
        self.world.Game.StartGameState=self.world.GRI.StartGameState=4
        self.world.Game.NumPlayers=1
        pri=Obj(ExpLevel=51,bSaveGameLoaded=True)
        pc=Obj(WorldInfo=self.world,PlayerReplicationInfo=pri,bDeleteMe=False,
               Class=Obj(Name='WillowPlayerController'))
        self.world.GRI.PRIArray=[pri]
        pri.Owner=pc
        pc.Pawn=Obj(WorldInfo=self.world,bDeleteMe=False,Controller=pc)
        self.poll()
        self.assertTrue(self.track.entered)
        self.track.request(pc,Obj(Mission=self.rows[0].MissionDef),None,None)
        self.world.TimeSeconds+=3
        self.poll()
        self.track.finish(self.world,self.engine)
        self.assertEqual([x.get('phase') for x in self.logs()[2:]],['entry','before_logout'])
        self.assertIsNone(self.tracker.ActiveMission)
        self.assertEqual(self.track.requests,0)
        self.seed.locate.assert_not_called()
        self.watch.sdk.hooks.add_hook.assert_not_called()
        self.tracker.SetActiveMission.assert_not_called()

    def test_reject_initial_selection_or_late_changes(self):
        with patch.object(self.tracker,'ActiveMission',self.rows[0].MissionDef):
            self.poll()
            self.assertTrue(self.track.ended)
            self.assertFalse(self.track.ready)
        for obj,key,bad in ((self.tracker,'GetActiveMission',lambda:self.rows[0].MissionDef),
                            (self.tracker,'bDataValidated',False),
                            (self.rows[0].MissionDef,'status',1),
                            (self.rows[0],'MissionDef',self.rows[1].MissionDef)):
            self.track=MissionTrack(self.path,self.watch,self.seed)
            self.poll()
            self.world.TimeSeconds+=4
            with patch.object(obj,key,bad):self.poll()
            self.assertTrue(self.track.ended)
            self.assertFalse(self.track.ready)

    def test_play_probe_never_requests_a_mission(self):
        probe=PlayProbe(self.path,self.watch)
        probe.poll(self.world,self.engine,self.seed)
        hooks=[call.args[0].split(':')[-1] for call in self.watch.sdk.hooks.add_hook.call_args_list]
        self.assertIn('BeginFire',hooks)
        self.assertNotIn('ServerSetActiveMission',hooks)
        self.assertNotIn('SetActiveMission',hooks)
        self.assertEqual(probe.journal(self.world,None,self.seed),
                         dict(completed_campaign=True,selected=False,selected_field=False,data_valid=True))
        self.tracker.SetActiveMission.assert_not_called()
        self.seed.locate.assert_not_called()
