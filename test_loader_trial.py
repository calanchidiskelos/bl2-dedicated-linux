from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock,patch

import lab
from init_watch import iw_interlude
from loader_trial import LoaderTrial,lt_empty,lt_stations,lt_garage_moved,lt_activation
from world_seed import WorldSeed


class LoaderTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.seed=Obj(seed=dict(mode=2,missions=[{}]*16),target='interlude_p',
                      attempted=False,accepted=False,verified=False,stage='precheck',
                      sdk=Obj(find_all=Mock(return_value=[])),watch=Obj(start=time.monotonic()),
                      world_levels=Mock(),snapshot=Mock(),locate=Mock(return_value=[1]*16))
        self.probe=LoaderTrial(Path(tmp.name)/'loader.jsonl',self.seed)
        dlc=Obj(InstalledContent=[1]*36,RejectedContent=[],bDlcEnumOutstanding=False,
                HasCompatibilityData=lambda:True,NeedsCompatibilityPack=lambda:False)
        self.engine=Obj(GamePlayers=[],DLCManager=dlc,DLCEnumerator=Obj(NamedDLCCompatibilityBundles=[1]*21))
        gri=Obj(OverpowerLevelModifier=0,PRIArray=[],GetCurrPlaythrough=lambda:0,StartGameState=0)
        self.world=Obj(_path_name=lambda:'Loader.TheWorld',NetMode=1,TimeSeconds=10,bStartup=False,bBegunPlay=True,
            Game=Obj(Class=Obj(Name='WillowCoopGameInfo'),NumPlayers=0,MaxPlayers=1,GameReplicationInfo=gri),
            GRI=gri,CommittedPersistentLevel=None,StreamingLevels=[],PreparingLevelNames=[],
            PrepareMapChange=Mock(),CommitMapChange=Mock(),IsInSeamlessTravel=lambda:False,
            IsMapChangeReady=lambda:True,IsPreparingMapChange=lambda:bool(self.world.PreparingLevelNames))
        gri.MissionTracker=Obj(WorldInfo=self.world,bDeleteMe=False,MissionList=[1]*287,
                              GetActiveMission=lambda:None,bDataValidated=False)
        def apply(gri,tracker,*,inherited_mode=False):
            if inherited_mode:self.assertEqual(gri.GetCurrPlaythrough(),2)
            self.poll()
            tracker.bDataValidated=True
            self.seed.verified=self.seed.accepted=True
            gri.GetCurrPlaythrough=lambda:2
        self.seed.apply=Mock(side_effect=apply)
        self.world.ServerTravel=Mock()
        self.event='Engine.GameInfo:Timer'

    def poll(self):
        if self.world.StreamingLevels==[1]:
            self.world.StreamingLevels=[Obj(bShouldBeVisible=True,LoadedLevel=Obj(),bIsVisible=True)]*6
        self.probe.poll(self.world,self.engine,self.event)

    def commit(self):
        self.poll()
        self.world.ServerTravel.assert_called_once_with('Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.StreamingLevels=[1]
        self.poll()

    def test_journal_before_commit_and_recheck_after_nine_seconds(self):
        self.commit()
        self.assertEqual(self.probe.phase,'mapped')
        self.world.TimeSeconds+=8.9
        self.poll()
        self.seed.snapshot.assert_called_once()
        self.world.TimeSeconds+=0.1
        self.poll()
        self.poll()
        self.assertEqual(self.probe.phase,'retained')
        self.assertEqual(self.seed.snapshot.call_count,2)
        self.seed.apply.assert_called_once()
        self.world.ServerTravel.assert_called_once()
        self.assertTrue(iw_interlude(self.world))
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.PreparingLevelNames=['Interlude_P']
        self.assertFalse(iw_interlude(self.world))

    def test_role_content_and_player_guards(self):
        for obj,key,value in ((self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),
                              (self.world.Game,'NumPlayers',1),(self.world.Game,'MaxPlayers',2),
                              (self.world.GRI,'PRIArray',[1]),(self.engine.DLCManager,'RejectedContent',[1]),
                              (self.engine.DLCEnumerator,'NamedDLCCompatibilityBundles',[]),
                              (self.world.GRI,'OverpowerLevelModifier',2)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.assertFalse(lt_empty(self.world,self.engine,self.seed,'loader'))
        self.seed.sdk.find_all.return_value=[Obj(Name='WillowPlayerController_0')]
        self.poll()
        self.world.ServerTravel.assert_not_called()

    def test_do_not_retry_an_unverified_apply(self):
        self.seed.apply.side_effect=None
        self.poll()
        self.poll()
        self.seed.apply.assert_called_once()
        self.assertTrue(self.probe.failed)
        self.world.ServerTravel.assert_not_called()

    def test_new_tracker_initialized_once(self):
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.StreamingLevels=[1]
        self.world.GRI.MissionTracker.bDataValidated=False
        self.world.GRI.GetCurrPlaythrough=lambda:0
        self.poll()
        self.poll()
        self.assertEqual(self.seed.apply.call_count,2)
        self.assertEqual(self.probe.phase,'mapped')

    def test_new_tracker_inherits_difficulty_only(self):
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.StreamingLevels=[1]
        self.world.GRI.MissionTracker.bDataValidated=False
        for attr,value in [('bStartup',True),('bBegunPlay',False),('IsInSeamlessTravel',lambda:True)]:
            with patch.object(self.world,attr,value):
                self.poll()
                self.assertEqual(self.seed.apply.call_count,1)
        self.poll()
        self.poll()
        self.seed.apply.assert_called_with(self.world.GRI,self.world.GRI.MissionTracker,inherited_mode=True)
        self.assertEqual(self.seed.apply.call_count,2)
        self.assertEqual(self.probe.phase,'mapped')

    def test_only_confirm_same_difficulty_on_a_new_unvalidated_tracker(self):
        tracker=self.world.GRI.MissionTracker
        gri=self.world.GRI
        gri.SetCurrentPlaythrough=Mock()
        mission=Obj(Class=Obj(Name='MissionDefinition'),ObjectiveDefs=[],ObjectiveSetDefs=[])
        seed=WorldSeed(Obj(),Mock(),dict(mode=2,level=50,active='m',missions=[dict(
            name='m',status=1,stage=50,progress=[],index=-1,heard=False)]),'Interlude_P')
        seed.describe=Mock()
        seed.snapshot=Mock(return_value=[mission])
        seed.structure=Obj
        tracker.InitializeWorldMissionState=Mock(return_value=False)
        for mode,validated,active in [(1,False,None),(2,True,None),(2,None,None),(2,False,mission)]:
            gri.GetCurrPlaythrough=Mock(return_value=mode)
            tracker.bDataValidated=validated
            tracker.GetActiveMission=Mock(return_value=active)
            seed.apply(gri,tracker,inherited_mode=True)
            tracker.InitializeWorldMissionState.assert_not_called()
        tracker.GetActiveMission=Mock(return_value=None)
        seed.apply(gri,tracker)
        tracker.InitializeWorldMissionState.assert_not_called()
        gri.SetCurrentPlaythrough.assert_not_called()
        seed.apply(gri,tracker,inherited_mode=True)
        tracker.InitializeWorldMissionState.assert_called_once()
        gri.SetCurrentPlaythrough.assert_not_called()
        self.assertFalse(seed.verified)

    def test_pending_change_blocks_travel(self):
        self.world.PreparingLevelNames=['MenuMap']
        self.poll()
        self.seed.apply.assert_not_called()
        self.world.ServerTravel.assert_not_called()

    def route_setup(self):
        self.seed.seed.update(complete=True,missions=[{}]*287)
        stations=['s'+str(i) for i in range(73)]
        self.world.GRI.FastTravelLocations=stations
        self.probe=LoaderTrial(self.probe.path,self.seed,stations,route=True)
        self.commit()
        self.world.TimeSeconds+=14
        self.poll()

    def air(self,visible=True):
        return [Obj(PackageName='SanctuaryAir_'+x,bShouldBeLoaded=visible,bShouldBeVisible=visible,
            LoadedLevel=Obj() if visible else None,bIsVisible=visible,bIsRequestingUnloadAndRemoval=False)
            for x in ('Audio','Combat','Dynamic','FX','Light','Side')]

    @patch('loader_trial.lt_stations',return_value=True)
    def test_round_trip_empty_never_enters_admission_phase(self,_):
        self.route_setup()
        self.assertEqual(self.probe.phase,'travel')
        self.assertEqual(self.world.ServerTravel.call_count,2)
        self.poll() # Late event on The Dust cannot trigger another trip.
        self.assertEqual(self.world.ServerTravel.call_count,2)
        self.world.ServerTravel.assert_called_with('SanctuaryAir_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
        for pkg in ('SanctuaryAir_P','Interlude_P'):
            self.world._path_name=lambda:pkg+'.TheWorld'
            self.world.StreamingLevels=self.air() if pkg=='SanctuaryAir_P' else [1]
            self.world.GRI.MissionTracker.bDataValidated=False
            self.poll()
            self.assertEqual(self.probe.phase,'mapped')
            self.world.TimeSeconds+=14
            self.poll()
        self.poll()
        self.assertEqual(self.probe.phase,'route_done')
        self.assertEqual(self.world.ServerTravel.call_count,3)
        self.world.ServerTravel.assert_called_with('Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
        self.world.PrepareMapChange.assert_not_called()
        self.world.CommitMapChange.assert_not_called()

    @patch('loader_trial.lt_stations',return_value=True)
    def test_sanctuary_requires_all_known_layers_and_explicit_visibility(self,_):
        self.route_setup()
        self.world._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.world.StreamingLevels=self.air(False)
        self.poll()
        self.assertTrue(all(x.bShouldBeVisible and x.bShouldBeLoaded for x in self.world.StreamingLevels))
        self.poll()
        self.assertEqual(self.probe.phase,'travel')
        for layer in self.world.StreamingLevels:
            layer.bIsVisible=True
            layer.LoadedLevel=Obj()
        self.poll()
        self.assertEqual(self.probe.phase,'mapped')

    @patch('loader_trial.lt_stations',return_value=True)
    def test_no_partial_requests_if_air_layout_differs(self,_):
        self.route_setup()
        self.world._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.world.StreamingLevels=self.air(False)
        self.world.StreamingLevels[-1].PackageName='Other'
        self.poll()
        self.assertTrue(self.probe.failed)
        self.assertFalse(any(x.bShouldBeLoaded or x.bShouldBeVisible for x in self.world.StreamingLevels))

    @patch('loader_trial.lt_stations',return_value=True)
    def test_round_trip_stops_on_player(self,_):
        self.route_setup()
        self.world._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.world.Game.NumPlayers=1
        self.poll()
        self.assertTrue(self.probe.failed)
        self.assertEqual(self.world.ServerTravel.call_count,2)

    def test_route_requires_completed_world(self):
        with self.assertRaises(ValueError):
            LoaderTrial(self.probe.path,self.seed,None,route=True)

    def test_route_cli_denies_guests_and_conflicting_probes(self):
        for mode in ('--guest','--campaign-guest','--listen-guest','--first-layer','--defer-scenes'):
            with self.subTest(mode=mode),patch('sys.argv',['lab.py','.','steam-travel',
                    '--completed-world','--route-check',mode]):
                with self.assertRaisesRegex(SystemExit,'Route check'):lab.main()

    def refresh_setup(self):
        self.seed.seed.update(complete=True,missions=[{}]*287)
        self.probe=LoaderTrial(self.probe.path,self.seed,['s'+str(i) for i in range(73)],refresh_dynamic=True)
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.StreamingLevels=[
            Obj(PackageName='Interlude_'+x,bShouldBeVisible=x!='Px',bShouldBeLoaded=x!='Px',
                LoadedLevel=Obj(),bIsVisible=x!='Px',bIsRequestingUnloadAndRemoval=False)
            for x in ('Px','Combat','Dynamic','Audio','Light','FX','Skybox')]
        self.poll()
        self.world.TimeSeconds+=10
        self.poll()
        return self.world.StreamingLevels[2]

    @patch('loader_trial.lt_stations',return_value=True)
    def test_dynamic_visibility_is_restored_and_journal_rechecked(self,stations):
        layer=self.refresh_setup()
        self.assertFalse(layer.bShouldBeVisible)
        self.assertTrue(layer.bShouldBeLoaded)
        self.assertTrue(self.world.StreamingLevels[1].bShouldBeVisible)
        self.poll()
        self.assertEqual(self.probe.refresh_phase,'hiding')
        layer.bIsVisible=False
        self.poll()
        self.assertTrue(layer.bShouldBeVisible)
        self.assertTrue(layer.bShouldBeLoaded)
        layer.bIsVisible=True
        self.poll()
        self.assertEqual(self.probe.phase,'mapped')
        self.world.TimeSeconds+=7
        self.poll()
        self.assertEqual(self.probe.phase,'retained')
        self.assertEqual(stations.call_count,2)
        self.assertEqual(self.seed.snapshot.call_count,2)

    @patch('loader_trial.lt_stations',return_value=True)
    def test_dynamic_layer_restored_on_error(self,_):
        layer=self.refresh_setup()
        self.world.GRI.MissionTracker.bDataValidated=False
        self.poll()
        self.assertTrue(self.probe.failed)
        self.assertTrue(layer.bShouldBeVisible)

    def test_refresh_cli_requires_empty_baseline(self):
        for mode in ('--guest','--campaign-guest','--listen-guest','--first-layer','--defer-scenes','--route-check'):
            with self.subTest(mode=mode),patch('sys.argv',['lab.py','.','steam-travel',
                    '--completed-world','--refresh-dynamic',mode]):
                with self.assertRaisesRegex(SystemExit,'Dynamic refresh'):lab.main()

    def test_listing_excludes_all_guest_and_route_modes(self):
        for mode in ('--guest','--campaign-guest','--listen-guest','--first-layer','--defer-scenes','--route-check'):
            with self.subTest(mode=mode),patch('sys.argv',['lab.py','.','steam-travel',
                    '--completed-world','--listing-only',mode]):
                with self.assertRaisesRegex(SystemExit,'Listing only'):lab.main()

    def test_garage_requires_standalone_completed_world(self):
        for mode in ('--guest','--campaign-guest','--listen-guest','--first-layer','--defer-scenes',
                     '--route-check','--listing-only','--refresh-dynamic'):
            with self.subTest(mode=mode),patch('sys.argv',['lab.py','.','steam-travel',
                    '--completed-world','--garage-event',mode]):
                with self.assertRaisesRegex(SystemExit,'Garage event'):lab.main()

    def test_map_receiver_requires_positive_test_and_valid_signature(self):
        fields=[Obj(Name=n,Class=Obj(Name=c+'Property'),PropertyFlags=128,
                    PropertyClass=Obj(_path_name=lambda:'Engine.Actor')) for n,c in
                    [('InOriginator','Object'),('InInstigator','Object'),('bTest','Bool'),('ReturnValue','Bool')]]
        fn=Obj(_path_name=lambda:'Engine.SequenceEvent:CheckActivate',_properties=lambda:fields)
        target=Obj(CheckActivate=Mock(_func=fn,return_value=False),ActivateCount=0,
                   bEnabled=True,bActive=False,bRegistered=True)
        self.assertFalse(lt_activation(target,self.world,Mock()))
        target.CheckActivate.assert_called_once_with(self.world,None,True)
        target.CheckActivate.reset_mock()
        target.CheckActivate.return_value=True
        with patch.object(fields[2],'Name','Wrong'):
            self.assertFalse(lt_activation(target,self.world,Mock()))
            target.CheckActivate.assert_not_called()
        self.assertTrue(lt_activation(target,self.world,Mock()))
        self.assertEqual(target.CheckActivate.call_count,2)
        target.CheckActivate.assert_called_with(self.world,None,False)

    def garage_start(self):
        self.seed.seed.update(complete=True,missions=[{}]*287)
        stations=['s'+str(i) for i in range(73)]
        self.world.GRI.FastTravelLocations=stations
        self.probe=LoaderTrial(self.probe.path,self.seed,stations,garage=True)
        self.commit()
        self.world.TimeSeconds+=10
        mission=Obj(_path_name=lambda:'GD_Episode06.M_Ep6_RescueRoland')
        self.seed.snapshot.return_value=[mission]
        tracker=self.world.GRI.MissionTracker
        tracker.GetMissionStatus=Mock(return_value=4)
        fn=Obj(_path_name=lambda:'WillowGame.MissionTracker:RunMissionCustomEvent',_properties=lambda:[
            Obj(Name='Mission',Class=Obj(Name='ObjectProperty'),PropertyFlags=128,
                PropertyClass=Obj(_path_name=lambda:'WillowGame.MissionDefinition')),
            Obj(Name='EventName',Class=Obj(Name='NameProperty'),PropertyFlags=128)])
        tracker.RunMissionCustomEvent=Mock(_func=fn)
        return mission,tracker

    @staticmethod
    def doors(pos,left,right):
        keys=['InterpActor_12','InterpActor_21']
        return dict(bindings={'SeqAct_Interp_3':dict(doors=keys,position=pos)},
                    doors={k:dict(xyz=[0,0,z],rotation=[0,0,0]) for k,z in zip(keys,(left,right))})

    def test_requires_movement_of_both_doors_and_animation(self):
        start=self.doors(0,0,0)
        for item in ({},self.doors(1,0,20),self.doors(0,10,20),self.doors(1,1,1)):
            self.assertFalse(lt_garage_moved(start,item))
        self.assertTrue(lt_garage_moved(start,self.doors(1,20,20)))

    @patch('loader_trial.lt_stations',return_value=True)
    def test_event_once_followed_by_station_journal_and_motion_checks(self,stations):
        mission,tracker=self.garage_start()
        with patch('loader_trial.cg_receiver',return_value=Obj(EventName='test_event')), \
                patch('loader_trial.CompareGarage.sample',side_effect=[self.doors(0,0,0),self.doors(1,10,20)]):
            self.poll()
            self.poll()
            self.assertEqual(self.probe.phase,'mapped')
            self.world.TimeSeconds+=11
            self.poll()
            self.poll()
        tracker.RunMissionCustomEvent.assert_called_once_with(mission,'test_event')
        self.assertEqual(stations.call_count,2)
        self.assertEqual(self.seed.snapshot.call_count,3)
        self.assertEqual(self.probe.phase,'retained')

    @patch('loader_trial.lt_stations',return_value=True)
    def test_event_refused_when_mission_not_complete(self,_):
        _,tracker=self.garage_start()
        tracker.GetMissionStatus.return_value=1
        self.poll()
        self.assertTrue(self.probe.failed)
        tracker.RunMissionCustomEvent.assert_not_called()

    @patch('loader_trial.lt_stations',return_value=True)
    def test_event_not_retried_on_ambiguous_receiver(self,_):
        _,tracker=self.garage_start()
        with patch('loader_trial.cg_receiver',side_effect=ValueError('garage_unique')) as receiver:
            self.poll()
            self.poll()
        self.assertEqual(receiver.call_count,1)
        self.assertTrue(self.probe.failed)
        tracker.RunMissionCustomEvent.assert_not_called()

    @patch('loader_trial.lt_stations',side_effect=[True,False])
    def test_route_cannot_depart_when_entries_disappear(self,stations):
        self.route_setup()
        self.assertTrue(self.probe.failed)
        self.world.ServerTravel.assert_called_once()

    def test_early_restoration_requires_all_layers_before_readiness(self):
        self.probe.first_layer=True
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.GRI.MissionTracker.bDataValidated=False
        self.world.StreamingLevels=[Obj(bShouldBeVisible=True,LoadedLevel=None,bIsVisible=False) for _ in range(6)]
        for i,layer in enumerate(self.world.StreamingLevels):
            layer.LoadedLevel=Obj()
            self.poll()
            self.assertEqual(self.probe.phase,'travel')
            layer.bIsVisible=True
            self.poll()
            self.assertEqual(self.seed.apply.call_count,2)
            self.assertEqual(self.probe.phase,'mapped' if i==5 else 'travel')
        self.assertTrue(self.seed.verified)
        self.world.TimeSeconds+=10
        self.poll()
        self.assertEqual(self.probe.phase,'retained')

    def test_fail_closed_if_first_visible_level_already_missed(self):
        self.probe.first_layer=True
        self.commit()
        self.assertTrue(self.probe.failed)
        self.assertEqual(self.seed.apply.call_count,1)

    def defer_target(self):
        self.probe.defer=True
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        self.world.GRI.MissionTracker.bDataValidated=False
        self.world.StreamingLevels=[
            Obj(PackageName='Interlude_'+x,bShouldBeVisible=x!='Px',bShouldBeLoaded=x!='Px',
                LoadedLevel=None,bIsVisible=False,bIsRequestingUnloadAndRemoval=False)
            for x in ('Px','Combat','Dynamic','Audio','Light','FX','Skybox')]
        self.poll()
        self.assertEqual(self.probe.held,self.world.StreamingLevels[1:3])
        for layer in self.world.StreamingLevels[1:]:
            layer.LoadedLevel=Obj()
            layer.bIsVisible=layer.bShouldBeVisible

    def test_deferred_visibility_restored_before_full_map_checks(self):
        self.defer_target()
        self.poll()
        self.assertFalse(self.probe.failed)
        self.assertFalse(self.probe.held)
        self.assertEqual(self.probe.phase,'travel')
        self.assertEqual(self.seed.apply.call_count,2)
        for layer in self.world.StreamingLevels[1:]:
            self.assertTrue(layer.bShouldBeVisible)
            layer.bIsVisible=True
        self.poll()
        self.assertEqual(self.probe.phase,'mapped')
        self.assertFalse(self.world.StreamingLevels[0].bShouldBeVisible)

    def test_release_on_journal_error_or_changed_streaming(self):
        self.defer_target()
        self.seed.apply.side_effect=ValueError()
        self.poll()
        self.assertTrue(self.probe.failed)
        self.assertFalse(self.probe.held)
        self.assertTrue(all(x.bShouldBeVisible for x in self.world.StreamingLevels[1:]))

    def test_stop_if_engine_starts_layer_before_requested(self):
        self.defer_target()
        self.probe.held[0].bIsVisible=True
        self.poll()
        self.assertTrue(self.probe.failed)
        self.assertFalse(self.probe.held)
        self.assertEqual(self.seed.apply.call_count,1)

    def test_wait_for_visible_destination(self):
        self.poll()
        self.world._path_name=lambda:'Interlude_P.TheWorld'
        layer=Obj(bShouldBeVisible=True,LoadedLevel=None,bIsVisible=False)
        self.world.StreamingLevels=[layer]*6+[Obj(bShouldBeVisible=False)]
        self.poll()
        layer.LoadedLevel=Obj()
        self.poll()
        self.assertEqual(self.probe.phase,'travel')
        layer.bIsVisible=True
        self.poll()
        self.assertEqual(self.probe.phase,'mapped')

    def test_loss_of_validation_after_commit(self):
        self.commit()
        self.world.GRI.MissionTracker.bDataValidated=False
        self.poll()
        self.assertFalse(self.seed.verified)
        self.assertTrue(self.probe.failed)

    def test_cli_rejects_unscoped_loader(self):
        for args in ([],['--guest'],['--listen-guest'],['--campaign-guest']):
            with patch('sys.argv',['lab.py','.','steam-travel','--via-loader',*args]):
                with self.assertRaisesRegex(SystemExit,'Loader'):lab.main()

    def test_completed_cli_rejects_crossed_experiments(self):
        for flags in (['--completed-world'],['--defer-scenes'],['--completed-world','--via-loader','--station-check'],
                      ['--completed-world','--via-loader','--resume-journal','trial-12345678'],
                      ['--completed-world','--via-loader','--defer-scenes','--first-layer'],
                      ['--first-layer','--campaign-guest']):
            with patch('sys.argv',['lab.py','.','steam-travel','--join-flow','selection',*flags]):
                with self.assertRaisesRegex(SystemExit,'Completed world|Deferred layers|First layer'):lab.main()


class AnnouncementTests(unittest.TestCase):
    def test_require_two_consistent_active_readbacks_on_new_session(self):
        from steam_session import announcement_ready
        data=dict(level=50,mode=2,verified=True)
        rows=[dict(action='campaign_before'),dict(action='campaign_after',campaign=data),
              dict(action='request'),dict(action='returned',accepted=True),
              dict(status='active',campaign=data,t=12.),dict(status='active',campaign=data,t=15.)]
        self.assertTrue(announcement_ready(rows,50))
        for i in range(len(rows)):
            self.assertFalse(announcement_ready(rows[:i]+rows[i+1:],50))
        for key,bad in [('mode',0),('level',0),('level',51),('verified',1)]:
            with patch.dict(rows[-1],campaign=dict(data,**{key:bad})):
                self.assertFalse(announcement_ready(rows,50))
        self.assertFalse(announcement_ready(rows+[rows[-1]],50))
        self.assertFalse(announcement_ready(rows,51))


class StationTests(unittest.TestCase):
    def setUp(self):
        self.names=['Interlude','Sanctuary']
        self.gri=Obj(FastTravelLocations=['interlude'],FastTravelLocationsBitfield=[1])
        self.arg=Obj(Name='TravelLocation',Class=Obj(Name='ObjectProperty'),PropertyFlags=128,
                     PropertyClass=Obj(_path_name=lambda:'WillowGame.TravelStationDefinition'))
        self.gri.Class=Obj(_properties=lambda:[])
        self.catalog=[Obj(Name=n,Class=Obj(Name='FastTravelStationDefinition'),
                          _path_name=lambda n=n:'GD_FastTravelStations.Zone2.'+n) for n in self.names+['Other']]
        self.sdk=Obj(find_all=lambda cls:self.catalog)
        fn=Obj(_properties=lambda:[self.arg],
               _path_name=lambda:'WillowGame.WillowGameReplicationInfo:AddFastTravelLocation')
        self.gri.AddFastTravelLocation=Mock(side_effect=lambda x:self.gri.FastTravelLocations.append(x.Name),_func=fn)

    def test_only_new_locations_and_check_retention(self):
        self.assertTrue(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.assertTrue(lt_stations(self.gri,self.names,Mock(),False,self.sdk))
        self.gri.AddFastTravelLocation.assert_called_once_with(self.catalog[1])
        self.gri.FastTravelLocations.pop()
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),False,self.sdk))

    def test_no_unknown_api_or_unexpected_locations(self):
        with patch.object(self.arg.Class,'Name','IntProperty'):
            self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        for collection in (self.catalog[1:],self.catalog+[Obj(Name='Interlude',Class=self.catalog[0].Class,extra=True)]):
            with patch.object(self,'catalog',collection):
                self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.FastTravelLocations.append('NotInSave')
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.assert_not_called()

    def test_base_catalog_only_no_ambiguous_stations(self):
        extra=Obj(Name='Sanctuary',Class=self.catalog[1].Class,_path_name=lambda:'GD_Sage_FastTravel.Sanctuary')
        self.catalog.append(extra)
        self.assertTrue(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.assert_called_once_with(self.catalog[1])
        self.catalog.pop(1)
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))

    def test_no_guest_station_trial(self):
        for flag in ('--guest','--listen-guest','--campaign-guest'):
            with patch('sys.argv',['lab.py','.','steam-travel','--station-check','--via-loader',flag]):
                with self.assertRaisesRegex(SystemExit,'Station check'):lab.main()

    def test_one_unique_definition_in_anemone_package(self):
        self.names[1]=self.catalog[1].Name='SanctuaryIntro'
        self.catalog[1]._path_name=lambda:'GD_Anemone_FastTravel.SanctuaryIntro'
        self.assertTrue(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.assert_called_once_with(self.catalog[1])

    def test_anemone_exception_requires_exact_reference(self):
        self.names[1]=self.catalog[1].Name='SanctuaryIntro'
        for route in ['GD_Other.SanctuaryIntro','GD_Anemone_FastTravel.Other',
                      'GD_Anemone_FastTravel.Zone.SanctuaryIntro']:
            self.catalog[1]._path_name=lambda:route
            self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.assert_not_called()

    def test_missing_or_duplicate_names_after_api_call_stop_the_trial(self):
        self.gri.AddFastTravelLocation.side_effect=lambda obj:None
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.side_effect=lambda obj:self.gri.FastTravelLocations.extend([obj.Name]*2)
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),False,self.sdk))

    def test_completed_catalog_resolves_only_the_known_collision(self):
        names=['Interlude','Sanctuary','Cliffs']+['Synthetic'+str(i) for i in range(70)]
        def place(parent,key,out=False):
            return Obj(Name=key,Class=Obj(Name='FastTravelStationDefinition'),bSendOnly=out,
                       _path_name=lambda:parent+'.'+key)
        self.catalog=[place('GD_FastTravelStations' if i<32 else 'GD_Sage_FastTravel',key,i>=63)
                      for i,key in enumerate(names)]
        self.catalog.extend([place('GD_Sage_FastTravel','Cliffs'),place('GD_Example','Unvisited')])
        query=Obj(_properties=lambda:[self.arg,Obj(Name='ReturnValue',PropertyFlags=128)],
                  _path_name=lambda:'WillowGame.WillowGameReplicationInfo:IsStationInList')
        self.gri.IsStationInList=Mock(_func=query,return_value=True)
        sink=Mock()
        self.assertTrue(lt_stations(self.gri,names,sink,True,self.sdk,True))
        sink.assert_any_call(registered=73)
        self.assertEqual(self.gri.AddFastTravelLocation.call_count,72)
        self.assertFalse(lt_stations(self.gri,names,Mock(),False,self.sdk,True))
        self.gri.FastTravelLocationsBitfield=[255]*9+[1]+[0]*6
        self.assertTrue(lt_stations(self.gri,names,Mock(),False,self.sdk,True))
        with patch.object(self.gri.IsStationInList,'return_value',False):
            self.assertFalse(lt_stations(self.gri,names,Mock(),True,self.sdk,True))
        self.gri.AddFastTravelLocation.reset_mock()
        self.catalog[-2]=place('GD_Sage_FastTravel','Sanctuary')
        self.assertFalse(lt_stations(self.gri,names,Mock(),True,self.sdk,True))
        self.gri.AddFastTravelLocation.assert_not_called()

    def test_multiple_foreign_definitions_or_bad_paths_cannot_be_applied(self):
        self.catalog[1]._path_name=lambda:'GD_Other.Zone.Sanctuary'
        self.catalog[0]._path_name=lambda:'GD_Other.Zone.Interlude'
        self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.catalog[1]._path_name=lambda:'GD_FastTravelStations.Zone2.Sanctuary'
        for route in ['','GD_Other.NoMatch','Game.Interlude']:
            self.catalog[0]._path_name=lambda:route
            self.assertFalse(lt_stations(self.gri,self.names,Mock(),True,self.sdk))
        self.gri.AddFastTravelLocation.assert_not_called()


class LoaderGateTests(unittest.TestCase):
    def test_completed_gate_checks_mission_and_station_readbacks(self):
        from steam_session import stations_ready,mission_ready
        loc=dict(expected=73,entries=73,matches=73,extra=0,bits=73,bytes=16)
        steps=[dict(loc,stations='before',entries=0,matches=0,bits=0,t=0),
               dict(loc,stations='after',t=1),dict(loc,stations='retained',t=10)]
        self.assertTrue(stations_ready(steps))
        for bad in (steps[:2],steps[1:],steps[::-1],steps+[dict(error='lost')]):
            self.assertFalse(stations_ready(bad))
        for key,bad in dict(t=6,entries=71,matches=72,bits=0,extra=1,bytes=8).items():
            with patch.dict(steps[-1],{key:bad}):self.assertFalse(stations_ready(steps))
        state=dict(field=None,getter=None)
        rows=[dict(before=state,saved=None,complete=True),
              dict(retained=state,ready=True,bound=False,complete=True)]
        self.assertTrue(mission_ready(rows,complete=True))
        self.assertFalse(mission_ready(rows))
        for key,bad in dict(ready=False,bound=True,complete=False,retained={}).items():
            with patch.dict(rows[-1],{key:bad}):self.assertFalse(mission_ready(rows,complete=True))

    def setUp(self):
        self.steps=[dict(phase='journal',ready=True,t=1),
                    dict(phase='journal',accepted=True,verified=True,validated=True,t=2),
                    dict(phase='commit',request='ServerTravel',t=3),
                    dict(phase='travel',inherited=False,mode=2,t=4),dict(phase='mapped',confirmed=True,streaming=8,t=6),
                    dict(phase='retained',verified=True,local=0,players=0,t=15)]
        state=dict(world='interlude_p',level=None,preparing=0,streaming=8,validated=True,
                   players=0,local=0,net=1)
        self.events=[dict(seq=0,world='loader',journal_result=True,validated=True,observers={},t=2),
                     dict(seq=1,world='interlude_p',journal_result=True,validated=True,observers={},t=5),
                     dict(seq=2,world='interlude_p',observer='roland_after'),
                     dict(seq=3,world='interlude_p',observer='ramp_after'),
                     dict(seq=4,phase='baseline',state=state,mode=2,t=16)]

    def test_require_journal_commit_and_empty_world_in_order(self):
        from steam_session import loader_ready
        self.assertTrue(loader_ready(self.steps,self.events))
        for i in range(len(self.steps)):
            self.assertFalse(loader_ready(self.steps[:i]+self.steps[i+1:],self.events))
        for i in range(len(self.events)):
            self.assertFalse(loader_ready(self.steps,self.events[:i]+self.events[i+1:]))
        for source,key,bad in ((self.events[0],'observers',{'roland_before':1}),
                (self.events[1],'validated',False),(self.events[2],'observer','roland_before'),
                (self.events[-1]['state'],'local',1),(self.events[-1]['state'],'level','menumap'),
                (self.steps[1],'accepted',False),(self.steps[-1],'t',12),
                (self.steps[3],'mode',1),(self.events[-1],'t',12)):
            with patch.dict(source,{key:bad}):
                self.assertFalse(loader_ready(self.steps,self.events))
        self.assertFalse(loader_ready(self.steps,self.events+[dict(seq=5,state={},t=18)]))

    def test_measure_late_observers_without_claiming_early_restore(self):
        from steam_session import loader_ready
        self.events[1:4]=[dict(seq=1,world='interlude_p',observer='roland_before'),
                          dict(seq=2,world='interlude_p',observer='ramp_before'),
                          dict(seq=3,world='interlude_p',journal_result=True,validated=True,
                               observers={'roland_before':3,'ramp_before':15},t=5)]
        self.assertFalse(loader_ready(self.steps,self.events))
        self.assertTrue(loader_ready(self.steps,self.events,require_early=False))
        self.events[3]['journal_result']=False
        self.assertFalse(loader_ready(self.steps,self.events,require_early=False))

    def test_incomplete_or_inherited_journal_is_never_an_admission_proof(self):
        from steam_session import loader_ready
        for obj,key,value in ((self.steps[3],'inherited',True),(self.events[1],'observers',None)):
            with patch.dict(obj,{key:value}):
                self.assertFalse(loader_ready(self.steps,self.events,require_early=False))
