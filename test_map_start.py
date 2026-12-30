import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch,Mock

from map_start import MapStart


class MapStartupTests(unittest.TestCase):
    def setUp(self):
        self.tracker=Obj(MissionList=[0]*287,bDeleteMe=False,bDataValidated=True)
        gri=Obj(PRIArray=[],MissionTracker=self.tracker)
        game=Obj(GameReplicationInfo=gri,NumPlayers=0,MaxPlayers=1,Class=Obj(Name='WillowCoopGameInfo'))
        self.world=Obj(NetMode=1,TimeSeconds=0,Game=game,GRI=gri,StreamingLevels=[1],PreparingLevelNames=[],
                       _path_name=lambda:'Interlude_P.TheWorld')
        self.tracker.WorldInfo=self.world
        self.actor=Obj(WorldInfo=self.world,Class=Obj(Name='Actor'))
        self.engine=Obj(GamePlayers=[],DLCManager=Obj(InstalledContent=[0]*36))
        self.seed=Obj(verified=False,attempted=False,locate=lambda t:[1,2],poll=Mock())
        self.track=Obj(ended=False,seed=self.seed,sdk=Obj(find_object=lambda *a:self.engine),
                       watch=Obj(start=time.monotonic()))
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.start=MapStart(Path(tmp.name)/'map.jsonl',self.track)

    def test_once_even_if_actor_is_created_inside_seed(self):
        def reenter(*a,**kw):
            self.start.early(self.actor,'nested')
            self.seed.verified=True
        self.seed.poll.side_effect=reenter
        self.start.early(self.actor,'first')
        self.start.early(self.actor,'timer')
        self.seed.poll.assert_called_once_with(self.world,self.engine,early=True)

    def test_never_seed_in_wrong_world_or_with_players(self):
        for obj,key,value in ((self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),
             (self.world,'_path_name',lambda:'MenuMap.TheWorld'),(self.world.Game,'NumPlayers',1),
             (self.world.GRI,'PRIArray',[1]),(self.engine.DLCManager,'InstalledContent',[]),
             (self.tracker,'MissionList',[1]),(self.seed,'attempted',True),(self.tracker,'bDeleteMe',True)):
            with patch.object(obj,key,value):self.start.early(self.actor,'timer')
        self.seed.poll.assert_not_called()

    def test_no_partial_seed(self):
        self.seed.locate=lambda t:[1,None]
        self.start.early(self.actor,'first')
        self.assertTrue(self.start.done)
        self.seed.poll.assert_not_called()

    def test_loader_observes_only_after_commit_and_never_uses_early_path(self):
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.StreamingLevels=[Obj(PackageName='Interlude_Dynamic',LoadedLevel=object())]
        self.track.entered=False
        self.track.index=lambda _:12
        self.track.sdk.find_all=lambda cls:[]
        self.seed.accepted=True
        event=Obj(InMission=object())
        self.start.observer(self.tracker,event,None,None)
        self.start.check(self.world,self.engine)
        self.assertFalse(self.start.observers or self.start.seen)
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel')
        self.start.early(self.actor,'timer')
        self.seed.poll.assert_not_called()
        self.assertFalse(self.start.done)
        self.start.observer(self.tracker,event,None,None)
        self.start.check(self.world,self.engine)
        self.assertEqual(self.start.seen,{'empty'})
        self.assertEqual(self.start.observers,{'12_after':1})

    def test_wait_for_validation_without_consuming_the_attempt(self):
        self.tracker.bDataValidated=False
        self.start.early(self.actor,'pre')
        self.assertFalse(self.start.done)
        self.seed.poll.assert_not_called()
        self.tracker.bDataValidated=True
        self.start.early(self.actor,'valid')
        self.seed.poll.assert_called_once_with(self.world,self.engine,early=True)

    def test_intermediate_acceptance_does_not_count_for_a_new_tracker(self):
        self.seed.accepted=True
        self.track.index=lambda _:12
        self.tracker.bDataValidated=False
        self.start.observer(self.tracker,Obj(InMission=object()),None,None)
        self.assertEqual(self.start.observers,{'12_before':1})
