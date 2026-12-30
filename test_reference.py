import json
from pathlib import Path
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch
import tempfile
import unittest
from campaign import campaign, completed_seed, fields, visited_stations, world_seed as project_world
from steam_session import seed_copy
import world_seed
from init_watch import iw_route, iw_get, iw_scalar, iw_names, iw_character, InitWatch


class CharacterTests(unittest.TestCase):
    def setUp(self):
        self.engine=Record(GamePlayers=[])
        self.pri=Record(bSaveGameLoaded=False,ExpLevel=51,PlayerName='private-name')
        self.world=Record(NetMode=1,PreparingLevelNames=[],GRI=Record(PRIArray=[self.pri]),
                          Game=Record(NumPlayers=1,MaxPlayers=1))
        self.pc=Record(Class=Record(Name='WillowPlayerController'),PlayerReplicationInfo=self.pri,
                       bDeleteMe=False,WorldInfo=self.world,GetExpLevelLoadedFromSavedGame=lambda:51,
                       GetCurrentPlaythrough=lambda:2,MissionPlaythroughs=[],MissionPlaythroughData=None)
        self.pri.Owner=self.pc
        self.pc.Pawn=Record(Controller=self.pc,WorldInfo=self.world,bDeleteMe=False,
                            GetExpLevel=lambda:1,GetGameStage=lambda:50,Weapon=None,
                            InvManager=Record(Backpack=['private-item'],InventoryChain=None))

    def test_detect_mismatch_without_exposing_items(self):
        state=iw_character(self.world,self.engine)
        self.assertEqual((state['save_level'],state['level'],state['stage']),(51,1,50))
        self.assertEqual(state['backpack'],1)
        self.assertIsNone(state['equipped'])
        self.assertIsNone(state['mission_data'])
        self.assertEqual(state['mission_pages'],0)
        self.assertFalse(state['loaded'])
        self.assertFalse(state['weapon'])
        self.assertNotIn('private',str(state))

    def test_only_one_remote_player_and_verified_pawn(self):
        for obj,key,value in [(self.engine,'GamePlayers',[1]),(self.world,'NetMode',2),
                              (self.world.Game,'NumPlayers',0),(self.world.GRI,'PRIArray',[1,2])]:
            with patch.object(obj,key,value):self.assertIsNone(iw_character(self.world,self.engine))
        self.pc.Pawn.Controller=None
        self.assertNotIn('weapon',iw_character(self.world,self.engine))
        self.pri.Owner=None
        self.assertEqual(iw_character(self.world,self.engine),dict(owner=False))

    def test_bounded_guest_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            normal=InitWatch(path,Record())
            normal.character_tick(self.world,self.engine)
            self.assertEqual(normal.character_samples,0)
            guest=InitWatch(path,Record(),guest=True)
            for i in range(75):
                guest.character_deadline=0
                guest.character_tick(self.world,self.engine)
            self.assertEqual(guest.character_samples,70)
            self.assertNotIn('private',path.read_text())
            self.assertIn('"save_level": 51',path.read_text())

    def test_logout_snapshot_skips_timer_and_does_not_invoke_game_functions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            guest=InitWatch(path,Record(),guest=True)
            guest.character_samples=70
            self.pri.bIsSaving=False
            self.pc.GetExpLevelLoadedFromSavedGame=Mock(side_effect=AssertionError)
            self.pc.CanSaveGame=Mock(side_effect=AssertionError)
            self.pc.SaveGame=Mock(side_effect=AssertionError)
            for name in ('CanSaveGame','DoReceivedSaveGameValuesMatchExpected'):
                self.assertIn(name,guest.guest_events['WillowGame.WillowPlayerController'])
                after=guest.guest_observer(name)
                for value in (True,False,False,0,None,'private'):
                    self.assertIsNone(after(self.pc,'private',value,None))
            guest.guest_observer('SaveGame')(self.pc,'private-filename',None,None)
            guest.before_logout(self.world,self.engine)
            self.pc.GetExpLevelLoadedFromSavedGame.assert_not_called()
            self.pc.CanSaveGame.assert_not_called()
            self.pc.SaveGame.assert_not_called()
            self.assertNotIn('private',path.read_text())
            snapshot=json.loads(path.read_text().splitlines()[-1])
            self.assertEqual(snapshot['before_logout'],dict(loaded=False,saving=False,pri_level=51))
            self.assertEqual(snapshot['observed_events']['SaveGame'],1)
            self.assertEqual(snapshot['server_checks']['CanSaveGame'],dict(yes=1,no=2,unknown=3))

    def test_boundaries_record_counts_before_and_after_without_player_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            guest=InitWatch(path,Record(),guest=True)
            self.world.Game.NumPlayers=0
            guest.guest_boundary('private',self.world,self.engine)
            guest.guest_boundary('prelogin',self.world,self.engine)
            guest.guest_observer('CanSaveGame')(self.pc,'private',False,None)
            guest.guest_boundary('after_logout',self.world,self.engine)
            rows=[json.loads(line) for line in path.read_text().splitlines() if 'guest_boundary' in line]
            self.assertEqual([x['guest_boundary'] for x in rows],['prelogin','after_logout'])
            self.assertEqual(rows[0]['observed_events'],{})
            self.assertEqual(rows[1]['server_checks']['CanSaveGame']['no'],1)
            self.assertNotIn('private',path.read_text())

    def test_logout_snapshot_only_for_one_remote_guest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            InitWatch(path,Record()).before_logout(self.world,self.engine)
            guest=InitWatch(path,Record(),guest=True)
            with patch.object(self.engine,'GamePlayers',[1]):
                guest.before_logout(self.world,self.engine)
            with patch.object(self.world.Game,'NumPlayers',0):
                guest.before_logout(self.world,self.engine)
            self.assertNotIn('before_logout',path.read_text())
            guest.before_logout(self.world,self.engine)
            self.assertIsNone(json.loads(path.read_text().splitlines()[-1])['before_logout']['saving'])


class VisitedStationsTests(unittest.TestCase):
    @staticmethod
    def record(names,last=b'Interlude'):
        # Length-delimited protobuf fields 16 and 17, all samples shorter than 128.
        return (b''.join(b'\x82\x01'+bytes([len(name)])+name for name in names)
                +b'\x8a\x01'+bytes([len(last)])+last)

    def test_order_and_case_preserved(self):
        raw=self.record([b'Z_1',b'Interlude',b'A'],b'interlude')
        self.assertEqual(visited_stations(raw),['Z_1','Interlude','A'])
        self.assertEqual(visited_stations(self.record([b'Interlude'])),['Interlude'])

    def test_count_and_length_bounds(self):
        names=[b'Interlude',b'X'*63]+[str(i).encode('ascii') for i in range(126)]
        self.assertEqual(len(visited_stations(self.record(names))),128)
        for invalid in ([],names+[b'Extra'],[b'Interlude',b'X'*64]):
            with self.assertRaises(ValueError):visited_stations(self.record(invalid))

    def test_reject_ambiguous_or_malformed_stations(self):
        for name in (b'',b'bad.name',b'A B',b'X\n',b'\xff',b'Interlude',b'INTERLUDE'):
            with self.assertRaises(ValueError):visited_stations(self.record([b'Interlude',name]))
        for raw in (self.record([b'Other']),self.record([b'A'],b'A.') ,
                    b'\x82\x01\x01A',b'\x80\x01\x01'+self.record([b'Interlude']),
                    self.record([b'Interlude'])+self.record([]),self.record([b'Interlude'])[:-1]):
            with self.assertRaises(ValueError):visited_stations(raw)


class CompletedSeedTests(unittest.TestCase):
    """Synthetic protobuf data only. No installation or real saves are required."""
    @staticmethod
    def varint(value):
        data=bytearray()
        while value>127:
            data.append(128|(value&127))
            value>>=7
        data.append(value)
        return bytes(data)

    @classmethod
    def field(cls,key,value):
        if isinstance(value,bytes):
            return cls.varint(key*8+2)+cls.varint(len(value))+value
        return cls.varint(key*8)+cls.varint(value)

    @classmethod
    def row(cls,i,changes=None):
        pairs={1:f'GD_Synthetic.M_{i}'.encode(),2:4,3:0,4:0,5:b'\x01',6:0,8:0,10:1,11:50}
        pairs.update(changes or {})
        return b''.join(cls.field(k,v) for k,v in pairs.items() if v is not None)

    @classmethod
    def setUpClass(cls):
        cls.rest=b''.join(cls.field(3,cls.row(i)) for i in range(1,287))

    def record(self,changes=None,*,selected=b'',tail=b'',extra=b'',rest=None,mode=2):
        f=self.field
        page=f(2,selected)+f(3,self.row(0,changes)+tail)+(self.rest if rest is None else rest)
        return (f(2,50)+f(7,2)+f(49,mode)+f(18,b'')*2+f(18,page)+extra)

    def test_completed_projection_without_character_or_rewards(self):
        sample=self.record({1:b'GD_Sample-A.M_One-B',3:1,4:9,5:b'\xe1\x03\x01',
            6:2**64-1,7:b'\x01\x03\x07'},extra=self.field(1,b'private'))
        seed=completed_seed(sample)
        self.assertEqual(set(seed),{'mode','level','complete','active','missions'})
        self.assertEqual((seed['mode'],seed['level'],seed['active'],seed['complete']),(2,50,None,True))
        self.assertEqual(len(seed['missions']),287)
        self.assertEqual(seed['missions'][0],dict(name='GD_Sample-A.M_One-B',status=4,
            progress=[481,1],index=-1,subsets=[1,3,7],heard=True,stage=50,dlc=9))
        self.assertEqual((seed['missions'][1]['dlc'],seed['missions'][1]['subsets']),(0,[]))
        self.assertNotIn('private',str(seed))
        with self.assertRaises(ValueError):project_world(sample)

    def test_only_complete_unselected_uvhm(self):
        for args in (dict(mode=1),dict(selected=b'GD_Synthetic.M_0'),dict(selected=b'!'),
                     dict(rest=b''),dict(extra=self.field(49,2)),
                     dict(extra=self.field(53,self.field(2,2**64-261))),
                     dict(rest=self.rest+self.field(3,self.row(287)))):
            with self.assertRaises(ValueError):completed_seed(self.record(**args))

    def test_reject_unexpected_fields_and_unsupported_states(self):
        for changes in ({1:b'gd_SYNTHETIC.m_1'},{1:b'GD_Test.M_0\n'},{2:1},{3:1},
                        {4:1},{3:1,4:255},{6:256},{6:2**64-2},{7:b'\x01\x01'},
                        {7:b'\x80\x02'},{8:1},{9:b'unknown'},{10:2},{11:0},{11:None}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                completed_seed(self.record(changes))
        for tail in (self.field(2,4), self.field(5,b'\x01'),self.field(7,b'\x01')*2,
                     b'\x2d'+bytes(4)):
            with self.assertRaises(ValueError):completed_seed(self.record(tail=tail))

    def test_only_bounded_nonnegative_packed_counters(self):
        progress=[0,127,128,255,1<<25,(1<<31)-1]
        encoded=b''.join(map(self.varint,progress))
        self.assertEqual(completed_seed(self.record({5:encoded}))['missions'][0]['progress'],progress)
        for raw in (1,b'',b'\x80',b'\x80\x00',self.varint(1<<31),b'\x01'*256):
            with self.assertRaises(ValueError):completed_seed(self.record({5:raw}))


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

    def test_interlude_never_initializes_on_a_different_map(self):
        world=Record(_path_name=lambda:'Glacial_P.TheWorld',NetMode=1,TimeSeconds=10,
                     GRI=Record(PRIArray=[],MissionTracker=Record()),PreparingLevelNames=[],
                     StreamingLevels=[1],Game=Record(NumPlayers=0,MaxPlayers=1))
        engine=Record(GamePlayers=[])
        with patch.object(world_seed,'iw_route',iw_route,create=True):
            probe=world_seed.WorldSeed(Record(),Mock(),{},'Interlude_P')
            probe.poll(world,engine)
            self.assertIsNone(probe.started)
            world._path_name=lambda:'Interlude_P.TheWorld'
            probe.poll(world,engine)
            self.assertEqual(probe.started,10)
            self.assertFalse(probe.attempted)
            with self.assertRaises(ValueError):
                world_seed.WorldSeed(Record(),Mock(),{},'Unknown_P')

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
