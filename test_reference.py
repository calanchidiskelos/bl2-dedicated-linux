from pathlib import Path
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch
import tempfile
import unittest
from campaign import campaign, fields, world_seed as project_world
from steam_session import seed_copy
import world_seed
from init_watch import iw_route, iw_get, iw_scalar, iw_names, InitWatch


class ReferenceTests(unittest.TestCase):
    def test_guest_trace_is_limited_and_does_not_read_parameters(self):
        class NoRead:
            def __getattribute__(self,name):raise AssertionError(name)
        cls='WillowGame.WillowPlayerController'
        name='ServerSetSaveGameData'
        sdk=Record(hooks=Record(Type=Record(POST=1),add_hook=Mock()))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            normal=InitWatch(path,sdk)
            normal.watch_guest(cls,name,cls+':'+name)
            guest=InitWatch(path,sdk,guest=True)
            guest.watch_guest(cls,'OtherMethod',cls+':OtherMethod')
            sdk.hooks.add_hook.assert_not_called()
            guest.watch_guest(cls,name,cls+':'+name)
            sdk.hooks.add_hook.assert_called_once()
            args=sdk.hooks.add_hook.call_args.args
            self.assertEqual(args[1],1)
            for _ in range(10):
                self.assertIsNone(args[-1](*([NoRead()]*4)))
            self.assertEqual(guest.guest_counts,{name:10})
            self.assertEqual(path.read_text().count('"guest_event"'),1)

    def test_guest_observation_never_reapplies_the_save(self):
        tracker=Record()
        gri=Record(PRIArray=[1],MissionTracker=tracker)
        world=Record(_path_name=lambda:'Glacial_P.TheWorld',NetMode=1,TimeSeconds=10,
                     GRI=gri,PreparingLevelNames=[],StreamingLevels=[1],Game=Record(NumPlayers=1,MaxPlayers=1))
        engine=Record(GamePlayers=[])
        with patch.object(world_seed,'iw_route',iw_route,create=True):
            probe=world_seed.WorldSeed(Record(),Mock(),{})
            probe.attempted=probe.accepted=probe.verified=True
            probe.watch.guest_counts={}
            probe.apply=Mock()
            probe.snapshot=Mock()
            probe.world_levels=Mock()
            for t in (10,12,13,16,25,30,55,80):
                world.TimeSeconds=t
                probe.poll(world,engine)
            self.assertEqual(probe.snapshot.call_count,3)
            self.assertEqual(probe.world_levels.call_count,3)
            world.Game.NumPlayers=0
            gri.PRIArray=[]
            probe.poll(world,engine)
            probe.apply.assert_not_called()
            self.assertEqual(probe.snapshot.call_count,3)

    def test_world_uses_native_mode_and_journal_without_a_player(self):
        helpers=dict(iw_route=iw_route,iw_get=iw_get,iw_scalar=iw_scalar,iw_names=iw_names)
        name='GD_A.M_Quest'
        mission=Record(_path_name=lambda:name,Class=Record(Name='MissionDefinition'),
                       ObjectiveDefs=[1],ObjectiveSetDefs=['set'],GameStage=0)
        state=Record(MissionDef=mission,ObjectivesProgress=[],Status=0,ActiveObjectiveSet=None)
        tracker=Record(MissionList=[state],GetActiveMission=lambda:None,
                       GetMissionStatus=lambda m:state.Status,SetActiveMission=Mock())
        gri=Record(CurrentPlaythrough=0)
        gri.GetCurrPlaythrough=lambda:gri.CurrentPlaythrough
        gri.SetCurrentPlaythrough=Mock(side_effect=lambda p,n:setattr(gri,'CurrentPlaythrough',n))
        def apply(entries,filtered,player):
            self.assertIsNone(player)
            self.assertEqual(filtered,[])
            row,=entries
            self.assertFalse(row.bNeedsRewards)
            state.Status=row.Status
            state.ActiveObjectiveSet=row.ActiveObjectiveSet
            state.ObjectivesProgress=row.ObjectivesProgress
            mission.GameStage=row.GameStage
            return True
        tracker.InitializeWorldMissionState=Mock(side_effect=apply)
        seed=dict(mode=2,level=50,active=name,missions=[dict(name=name,progress=[2],status=1,
                                                             index=0,heard=True,stage=51)])
        probe=world_seed.WorldSeed(Record(make_struct=lambda _:Record()),Mock(),seed)
        with patch.dict(vars(world_seed),helpers):
            probe.apply(gri,tracker)
            self.assertTrue(probe.verified)
            self.assertEqual(mission.GameStage,51)
            gri.SetCurrentPlaythrough.assert_called_once_with(None,2)
            tracker.InitializeWorldMissionState.assert_called_once()
            state.ObjectivesProgress=[1]
            probe.snapshot(gri,tracker)
            self.assertFalse(probe.verified)

    def test_unknown_reference_does_not_initialize_the_world(self):
        for raw in (b'',bytes.fromhex('10 32 38 02 88 03 02'),bytes.fromhex('10 32 38 02 88 03 01')):
            with self.assertRaises(ValueError):project_world(raw)

    def test_seed_disabled_when_joined_or_no_compatibility(self):
        gri=Record(PRIArray=[],MissionTracker=Record(MissionList=[1]))
        world=Record(_path_name=lambda:'Glacial_P.TheWorld',NetMode=1,TimeSeconds=10,
                     GRI=gri,PreparingLevelNames=[],StreamingLevels=[1],Game=Record(NumPlayers=0,MaxPlayers=1))
        manager=Record(HasCompatibilityData=lambda:True,NeedsCompatibilityPack=lambda:False,RejectedContent=[])
        engine=Record(GamePlayers=[],DLCManager=manager)
        with patch.object(world_seed,'iw_route',iw_route,create=True):
            probe=world_seed.WorldSeed(Record(find_all=lambda _:[]),Mock(),{})
            probe.apply=Mock()
            probe.poll(world,engine)
            world.TimeSeconds=14
            for obj,attr,invalid in [(world,'NetMode',0),(world.Game,'NumPlayers',1),
                                     (world.Game,'MaxPlayers',2),(engine,'GamePlayers',[1]),
                                     (gri,'PRIArray',[1]),(world,'PreparingLevelNames',[1])]:
                with patch.object(obj,attr,invalid):
                    probe.poll(world,engine)
                    self.assertFalse(probe.attempted)
            with patch.object(manager,'RejectedContent',[1]):
                probe.poll(world,engine)
            probe.apply.assert_not_called()
            self.assertTrue(probe.attempted)

    def test_single_offline_call(self):
        gri=Record(PRIArray=[],MissionTracker=Record(MissionList=[1]))
        world=Record(_path_name=lambda:'Glacial_P.TheWorld',NetMode=1,TimeSeconds=10,
                     GRI=gri,PreparingLevelNames=[],StreamingLevels=[1],Game=Record(NumPlayers=0,MaxPlayers=1))
        engine=Record(GamePlayers=[],DLCManager=Record(HasCompatibilityData=lambda:True,
                      NeedsCompatibilityPack=lambda:False,RejectedContent=[]))
        with patch.object(world_seed,'iw_route',iw_route,create=True):
            probe=world_seed.WorldSeed(Record(find_all=lambda _:[]),Mock(),{})
            probe.apply=Mock()
            probe.snapshot=Mock()
            for t in (10,11,14,15,19,24,30,40):
                world.TimeSeconds=t
                probe.poll(world,engine)
            probe.apply.assert_called_once_with(gri,gri.MissionTracker)
            probe.snapshot.assert_called_once_with(gri,gri.MissionTracker)

    def test_seed_only_in_empty_prefix_once(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/'prefix'
            seed=Path(work)/'seed'
            src=seed/('1'*17)/'Save0001.sav'
            src.parent.mkdir(parents=True)
            src.write_bytes(b'\x01'*100)
            self.assertIsNone(seed_copy(folder,seed))
            docs=folder/'pfx/drive_c/users/steamuser/Documents'
            docs.mkdir(parents=True)
            path=seed_copy(folder,seed)
            self.assertTrue(path.is_relative_to(docs))
            self.assertEqual(path.read_bytes(),src.read_bytes())
            with self.assertRaises(FileExistsError):seed_copy(folder,seed)
            path.write_bytes(b'changed')
            self.assertEqual(src.read_bytes(),b'\x01'*100)

    def test_symlink_never_used_for_seed(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/'prefix'
            seed=Path(work)/'seed'
            src=seed/('1'*17)/'Save0001.sav'
            src.parent.mkdir(parents=True)
            src.write_bytes(b'\x01'*100)
            docs=folder/'pfx/drive_c/users/steamuser/Documents'
            docs.parent.mkdir(parents=True)
            docs.symlink_to(work,target_is_directory=True)
            with self.assertRaises(ValueError):seed_copy(folder,seed)

    def test_truncated_and_invalid_fields(self):
        for x in (b'\x88',b'\x0a\x02\x42',b'\0',b'\xff'*11,b'\x08'+b'\x80'*10):
            with self.assertRaises(ValueError):fields(x)

    def test_playthrough_and_diary(self):
        row=campaign(bytes.fromhex('10 32 38 02 88 03 02 92 01 04 1a 02 10 04'))
        self.assertEqual((row['level'],row['last'],row['completed_modes']),(50,2,2))
        self.assertEqual(row['diaries'][0]['status'],{4:1})

    def test_bl2_expanded_playthrough(self):
        # -(1 << 8 | 2), one additional playthrough, stored as signed int32
        row=campaign(bytes.fromhex('38 01 88 03 01 aa 03 0d 10 fe fd ff ff ff ff ff ff ff 01 20 01'))
        self.assertEqual((row['last'],row['completed_modes']),(2,2))
