"""State transitions with synthetic UE3 objects and no game, files or network required."""
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch
import json
import sys
import tempfile
import time
import unittest

import lab
from init_watch import iw_start_state
from evidence import publication_evidence
from join_flow import JoinFlow
from steam_session import selection_ready


class Advance:
    def __init__(self,game,gri):
        self.game=game
        self.gri=gri
        self.calls=0
        self._func=Obj(_path_name=lambda:'WillowGame.WillowGameInfo:UpdateStartGameState',
                       _properties=lambda:[],FunctionFlags=0x20002)
    def __call__(self):
        self.calls+=1
        self.game.StartGameState+=1
        self.gri.StartGameState+=1


class SelectionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file=Path(tmp.name)/'trace.jsonl'
        sdk=Obj(find_all=lambda cls:[],find_object=lambda kind,path:Obj(_path_name=lambda:path),
                hooks=Obj(Type=Obj(PRE=0,POST_UNCONDITIONAL=2),add_hook=Mock()))
        self.watch=Obj(sdk=sdk,start=time.monotonic())
        self.flow=JoinFlow(self.file,self.watch,'selection')
        self.seed=Obj(target='interlude_p',accepted=True,verified=True,recheck=None,stage='retained')
        self.gri=Obj(StartGameState=0,PRIArray=[],MissionTracker=Obj(),GetCurrPlaythrough=lambda:2)
        self.game=Obj(NumPlayers=0,MaxPlayers=1,Class=Obj(Name='WillowCoopGameInfo'),
                      GameReplicationInfo=self.gri,StartGameState=0)
        self.advance=Advance(self.game,self.gri)
        self.game.UpdateStartGameState=self.advance
        self.world=Obj(NetMode=1,Game=self.game,GRI=self.gri,TimeSeconds=16,StreamingLevels=[1],
                       PreparingLevelNames=[],_path_name=lambda:'Interlude_P.TheWorld')
        self.engine=Obj(GamePlayers=[],DLCManager=Obj(InstalledContent=[0]*36,RejectedContent=[]))

    def poll(self):
        self.flow.poll(self.world,self.engine,self.seed)
        self.world.TimeSeconds+=5

    def rows(self):
        return [json.loads(line) for line in self.file.read_text().splitlines()]

    def test_wait_for_readback_and_never_advance_from_two(self):
        self.poll()
        self.assertEqual(self.advance.calls,2)
        self.assertFalse(selection_ready(self.rows()))
        self.poll()
        self.poll()
        self.assertTrue(selection_ready(self.rows()))
        self.assertEqual(self.advance.calls,2)
        self.assertEqual(self.game.StartGameState,2)
        self.assertEqual(self.gri.StartGameState,2)
        self.assertFalse(selection_ready(self.rows()+[dict(join_status='stopped')]))
        self.assertFalse(selection_ready(self.rows()[:-1]+[dict(self.rows()[-1],players=1)]))
        self.assertFalse(selection_ready(self.rows()+[dict(join_event='PlayerAdded',players=0)]))
        self.assertFalse(selection_ready([dict(self.rows()[0],waiting=False)]+self.rows()[1:]))
        self.assertFalse(selection_ready([None]))

    def test_missing_wait_hook_blocks_transition(self):
        self.watch.sdk.find_object=lambda *args:None
        self.poll()
        self.assertEqual(self.advance.calls,0)
        self.assertFalse(selection_ready(self.rows()))

    def test_confirmed_loader_allows_selection_and_observes_login(self):
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel')
        self.poll()
        self.poll()
        self.assertTrue(selection_ready(self.rows()))
        self.game.WorldInfo=self.world
        self.flow.hook('PostLogin','pre')(self.game,None,None,None)
        self.assertTrue(self.flow.closed)
        self.assertEqual(self.rows()[-1]['join_event'],'PostLogin')

    def test_uncommitted_loader_blocks_transition_and_hooks(self):
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'MenuMap.TheWorld:PersistentLevel')
        self.game.WorldInfo=self.world
        self.flow.hook('PostLogin','pre')(self.game,None,None,None)
        self.assertFalse(self.flow.closed)
        self.poll()
        self.assertEqual(self.advance.calls,0)
        self.assertFalse(selection_ready(self.rows()))

    def test_stale_state_after_successful_transitions_is_rejected(self):
        self.poll()
        self.gri.StartGameState=0
        self.poll()
        self.assertFalse(selection_ready(self.rows()))
        self.assertEqual(self.advance.calls,2)

    def test_observer_never_calls_an_engine_transition(self):
        self.flow=JoinFlow(self.file,self.watch,'observe')
        self.poll()
        self.assertEqual(self.advance.calls,0)
        self.assertFalse(selection_ready(self.rows()))

    def test_invalid_states_not_treated_as_zero(self):
        for v in (None,False,'0',5,-1,0.5,-0.5):
            self.assertIsNone(iw_start_state(Obj(StartGameState=v)))

    def test_preconditions(self):
        for obj,key,value in (
                (self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),
                (self.game,'NumPlayers',1),(self.game,'MaxPlayers',2),(self.game,'StartGameState',1),
                (self.gri,'StartGameState',3),(self.gri,'PRIArray',[1]),(self.seed,'verified',False),
                (self.seed,'recheck',25),(self.seed,'accepted',False),(self.seed,'stage','guest_check'),
                (self.world,'PreparingLevelNames',['next']),(self.world,'StreamingLevels',[]),
                (self.world,'_path_name',lambda:'MenuMap.TheWorld'),(self.seed,'target','glacial_p'),
                (self.watch.sdk,'find_all',lambda cls:[Obj(Name='WillowPlayerController_0')]),
                (self.advance._func,'FunctionFlags',42),(self.engine.DLCManager,'RejectedContent',[1]),
                (self.advance._func,'_properties',lambda:[Obj(PropertyFlags=128,Name='Param')])):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.flow=JoinFlow(self.file,self.watch,'selection')
                self.poll()
                self.assertEqual(self.advance.calls,0)

    def test_failed_first_transition_is_not_repeated(self):
        self.game.UpdateStartGameState=Mock(_func=self.advance._func)
        self.poll()
        self.poll()
        self.game.UpdateStartGameState.assert_called_once_with()
        self.assertFalse(selection_ready(self.rows()))

    def test_called_during_login_never_changes_state(self):
        class Private:
            def __getattribute__(self,name):raise AssertionError()
        self.game.WorldInfo=self.world
        self.flow.hook('PostLogin','pre')(self.game,Private(),None,None)
        self.poll()
        self.assertEqual(self.advance.calls,0)
        self.assertEqual(self.rows()[0]['join_event'],'PostLogin')

    def test_missing_isolation_flags(self):
        base=['--world-seed','--reference-save=Save0001.sav','--discover','--broadcast',
              '--dlc-trace','--refresh-before-travel','--init-compatibility']
        for omit in base:
            with patch.object(sys,'argv',['lab.py','.','steam-travel','--join-flow=selection',
                                          *[item for item in base if item!=omit]]):
                with self.assertRaisesRegex(SystemExit,'Join flow'):lab.main()


class PublicationTests(unittest.TestCase):
    def setUp(self):
        def event(name,phase='post',**fields):
            return dict(join_event=name,phase=phase,players=1,gri_state=2,**fields)
        self.trace=[event('PostLogin'),event('WaitForGRI','pre'),
                    event('ClientPublishCachedSaveGameToPRI','pre',nested=['WaitForGRI']),
                    event('WaitForGRI'),event('ServerUpdatePRIWithSaveGame',pri_level=51),
                    event('ApplyInventorySaveGameData',pri_level=51,pawn=True,loaded=True)]

    def test_request_reply_and_equipment_are_distinct(self):
        first=publication_evidence(self.trace[:4])
        self.assertTrue(first['nested_publish'])
        self.assertFalse(first['update_received'])
        second=publication_evidence(self.trace[:5])
        self.assertEqual(second['level'],51)
        self.assertFalse(second['applied_inventory'])
        result=publication_evidence(self.trace)
        self.assertTrue(result['applied_inventory'])
        self.assertFalse(result['applied_weapon'])

    def test_cannot_join_incomplete_or_unrelated_events(self):
        for index,change in ((0,dict(gri_state=0)),(2,dict(nested=[])),(3,dict(join_event='Logout')),
                             (4,dict(pri_level=True)),(5,dict(pawn=False)),(5,dict(pri_level=1))):
            trace=self.trace.copy()
            trace[index]=dict(trace[index],**change)
            with self.subTest(change=change):
                self.assertFalse(publication_evidence(trace)['applied_inventory'])
