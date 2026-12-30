import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch,Mock

from compare_init import InitCompare,ci_interlude
import lab


class CompareInitTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path=Path(tmp.name)/'compare.jsonl'
        self.watch=Obj(sdk=Obj(),listen=False,start=time.monotonic())
        self.probe=InitCompare(path,self.watch)
        self.probe.bound=True
        self.probe.ai.sample=Mock(return_value={'scanned':1})
        self.probe.dialog.sample=Mock(return_value={'manager':True})
        self.probe.garage.sample=Mock(return_value={'doors':{}})
        self.world=Obj(NetMode=1,PreparingLevelNames=[],StreamingLevels=[1],
            Game=Obj(Class=Obj(Name='WillowCoopGameInfo'),NumPlayers=0,MaxPlayers=1,StartGameState=2),
            GRI=Obj(PRIArray=[],StartGameState=2,MissionTracker=Obj(bDataValidated=True),
                    GetCurrPlaythrough=lambda:2),
            _path_name=lambda:'Interlude_P.TheWorld:PersistentLevel.WorldInfo_0')
        self.engine=Obj(GamePlayers=[])

    def test_compare_only_matching_role_and_map(self):
        self.assertTrue(ci_interlude(self.world,self.engine,False))
        for obj,key,value in ((self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),
                              (self.world,'PreparingLevelNames',[1]),(self.world.Game,'NumPlayers',2)):
            with patch.object(obj,key,value):self.assertFalse(ci_interlude(self.world,self.engine,False))
        self.world.NetMode=2
        self.engine.GamePlayers=[1]
        self.world.Game.NumPlayers=1
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.CommittedPersistentLevel=None
        self.assertFalse(ci_interlude(self.world,self.engine,True))
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld')
        self.assertTrue(ci_interlude(self.world,self.engine,True))

    def test_dedicated_loader_requires_loaded_interlude_and_selection_for_garage(self):
        w=self.world
        w._path_name=lambda:'Loader.TheWorld'
        w.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld')
        self.assertTrue(ci_interlude(w,self.engine,False))
        for key,value in (('CommittedPersistentLevel',None),('StreamingLevels',[]),
                          ('StreamingLevels',None),('PreparingLevelNames',['Other']),
                          ('CommittedPersistentLevel',Obj(_path_name=lambda:'Other.TheWorld'))):
            with patch.object(w,key,value):
                self.assertFalse(ci_interlude(w,self.engine,False))
        self.probe.map_time=time.monotonic()-8
        w.Game.StartGameState=w.GRI.StartGameState=0
        self.probe.poll(w,self.engine,'Engine.GameInfo:PostCommitMapChange')
        self.probe.ai.sample.assert_called_once_with(w,self.engine,None)
        self.probe.dialog.sample.assert_called_once_with(w,self.engine,None)
        self.probe.garage.sample.assert_not_called()
        w.Game.StartGameState=w.GRI.StartGameState=2
        self.probe.poll(w,self.engine,'Engine.GameInfo:StartMatch')
        self.probe.garage.sample.assert_called_once_with(w,self.engine,None)

    def test_snapshot_once_per_stable_phase(self):
        self.probe.map_time=time.monotonic()-8
        for i in range(3):
            self.probe.poll(self.world,self.engine,'Engine.GameInfo:StartMatch')
        self.probe.garage.sample.assert_called_once_with(self.world,self.engine,None)
        self.world.Game.NumPlayers=1
        pc=Obj(WorldInfo=self.world,bDeleteMe=False,Pawn=Obj(),name='never logged')
        pc.Pawn.Controller=pc
        pri=Obj(Owner=pc,bSaveGameLoaded=False)
        self.world.GRI.PRIArray=[pri]
        self.probe.poll(self.world,self.engine,'Engine.GameInfo:PostLogin')
        self.assertEqual(self.probe.garage.sample.call_count,1)
        pri.bSaveGameLoaded=True
        self.probe.poll(self.world,self.engine,'Engine.GameInfo:StartMatch')
        self.assertEqual(self.probe.garage.sample.call_count,2)
        self.probe.dialog.sample.assert_called_with(self.world,self.engine,pc)
        text=self.probe.path.read_text()
        self.assertNotIn('never logged',text)
        self.assertEqual([x['at'] for x in map(json.loads,text.splitlines()) if 'garage' in x],
                         ['baseline','guest'])

    def test_loader_can_play_in_state_zero(self):
        self.probe.map_time=time.monotonic()-8
        self.probe.listen=True
        self.world.NetMode=2
        self.world.Game.NumPlayers=1
        self.world.Game.StartGameState=self.world.GRI.StartGameState=0
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld')
        pc=Obj(Class=Obj(Name='WillowPlayerController'),WorldInfo=self.world,bDeleteMe=False,Pawn=None)
        self.engine.GamePlayers=[Obj(Actor=pc)]
        self.probe.poll(self.world,self.engine,'Engine.GameInfo:StartMatch')
        self.probe.garage.sample.assert_not_called()
        pc.Pawn=Obj(Controller=pc)
        self.probe.poll(self.world,self.engine,'Engine.GameInfo:StartMatch')
        self.probe.garage.sample.assert_called_once_with(self.world,self.engine,pc)

    def test_observers_are_ordered_by_successful_journal_call(self):
        obs=self.probe.callback('WillowGame.MissionTracker:RegisterMissionObserver')
        init=self.probe.callback('WillowGame.MissionTracker:InitializeWorldMissionState')
        obj=Obj(WorldInfo=self.world)
        args=Obj(InMission=Obj(_path_name=lambda:'GD_Episode06.M_Ep6_RescueRoland'))
        init(Obj(WorldInfo=Obj(_path_name=lambda:'menumap.TheWorld')),None,True,None)
        init(obj,None,False,None)
        obs(obj,args,None,None)
        init(obj,None,True,None)
        obs(obj,args,None,None)
        self.assertEqual(self.probe.observers,{'roland_before':1,'roland_after':1})

    def test_cli_rejects_replayed_journal_and_incomplete_isolation(self):
        for flags in ([],['--private-audio'],['--listen-guest'],
                      ['--private-audio','--early-journal','--mission-track','--resume-journal','trial-abcdefgh']):
            with patch('sys.argv',['lab.py','.','steam-travel','--compare-init',*flags]):
                with self.assertRaisesRegex(SystemExit,'Compare the original campaign'):lab.main()

    def test_failed_probe_does_not_hide_other_measurements(self):
        self.probe.ai.sample.side_effect=ValueError('not logged')
        self.probe.poll(self.world,self.engine,'Engine.GameInfo:Timer')
        row=json.loads(self.probe.path.read_text().splitlines()[-1])
        self.assertEqual(row['ai'],dict(error='ValueError'))
        self.assertTrue(row['dialog']['manager'])
