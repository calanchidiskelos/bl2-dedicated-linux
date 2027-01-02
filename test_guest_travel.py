"""Synthetic terminal requests. No game, account or network is needed."""
import json
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock,patch
import tempfile
import unittest

import guest_travel as gt
from steam_session import terminal_ready,transition_count,reconnect_gate,reconnect_log_gate,retained_announcement


class TerminalTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.block=object()
        self.station=Obj(Name='Sanctuary',Class=Obj(Name='FastTravelStationDefinition'),
                         bSendOnly=False,_path_name=lambda:'GD_FastTravelStations.Sanctuary.Sanctuary')
        self.sdk=Obj(hooks=Obj(Block=self.block),find_all=Mock(return_value=[self.station]),find_object=Mock())
        self.gri=Obj(FastTravelLocations=['Sanctuary'],IsStationInList=Mock(return_value=True))
        self.game=Obj(NumPlayers=1)
        self.w=Obj(Game=self.game,GRI=self.gri,ServerTravel=Mock(),_path_name=lambda:'Interlude_P.TheWorld')
        self.pc=Obj(WorldInfo=self.w)
        self.gri.PRIArray=[Obj(Owner=self.pc)]
        self.loader=Obj(complete=True,stations=['s']*73,route=False,phase='retained',failed=False,seed=Obj(sdk=self.sdk))
        self.t=gt.GuestTravel(Path(folder.name)/'test.jsonl',self.loader,protect=False)
        self.t.phase='armed'
        self.t.guest=Mock(return_value=self.pc)
        self.t.verify=Mock(return_value=True)
        self.t.emit=Mock()
        self.rpc=self.t.callback('ServerTeleportPlayerToStation')

    def request(self):
        result=self.rpc(self.pc,Obj(StationDefinition=self.station),None,None)
        self.assertIs(result,self.block)

    def test_no_session_without_confirmed_guards_and_both_stations(self):
        rows=[dict(event='registered',guards=6,world='interlude_p',seamless=True),
              dict(event='station',key='sanctuary',ok=True),dict(event='station',key='interlude',ok=True)]
        self.assertTrue(terminal_ready(rows))
        self.assertFalse(terminal_ready(rows,protected=True))
        rows[0].update(protected=True,empty=False)
        self.assertTrue(terminal_ready(rows,protected=True))
        for i in range(len(rows)):self.assertFalse(terminal_ready(rows[:i]+rows[i+1:]))
        self.assertFalse(terminal_ready(rows+[dict(event='failed')]))
        rows[0]['seamless']=False
        self.assertFalse(terminal_ready(rows))

    def test_isolated_lan_retention_needs_all_three_stages(self):
        checks=[dict(event='lan_check',world=world,stage=stage,seconds=sec,verified=True)
                for world,stage,sec in [('interlude_p','departure',72),('sanctuaryair_p','reopen',10),
                                        ('sanctuaryair_p','retained',81)]]
        self.assertTrue(retained_announcement(checks))
        for bad in (checks[1:],checks[::-1],checks+[dict(event='failed')],checks[:2]+[dict(checks[2],seconds=None)],
                    checks[:2]+[dict(checks[2],seconds=59)],checks[:2]+[dict(checks[2],verified=False)]):
            self.assertFalse(retained_announcement(bad))

    def test_no_retention_claim_with_full_slot_or_foreign_session(self):
        with self.assertRaises(ValueError):gt.GuestTravel(self.t.path,self.loader,reconnect=True,keep_lan=True)
        self.loader.route=True
        trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,keep_lan=True)
        trial.emit=Mock()
        settings=Obj(Class=Obj(Name='WillowOnlineGameSettings'),bIsLanMatch=True,bIsDedicated=True,
            bAllowJoinInProgress=True,bShouldAdvertise=True,NumPublicConnections=1,NumPrivateConnections=0,
            NumOpenPublicConnections=1)
        self.w.TimeSeconds=83
        self.game.GameInterface=Obj(LanAnnouncePort=14001,LanBeaconState=1,GetGameSettings=Mock(return_value=settings))
        self.game.PlayerReplicationInfoClass=Obj(ClassDefaultObject=Obj(SessionName='Game'))
        self.assertFalse(trial.lan_verified(self.w,'retained'))
        self.game.NumPlayers=0
        with patch.object(gt,'LAN',Obj(campaign_level=50),create=True),patch.object(
                gt,'lan_campaign_readback',return_value={'verified':True}):
            self.assertTrue(trial.lan_verified(self.w,'retained'))
            for key in ('NumOpenPublicConnections','bIsLanMatch','bIsDedicated','bShouldAdvertise'):
                with patch.object(settings,key,0):
                    self.assertFalse(trial.lan_verified(self.w,'retained'))

    def test_require_the_selected_transition_after_the_first_map(self):
        def log(*maps):return ''.join('Log: Bringing World '+m+'.TheWorld up for play\n' for m in maps)
        start=log('MenuMap','Loader','Interlude_P')
        self.assertEqual(transition_count(start+log('Loader'),'loader'),0)
        air=start+log('Loader','SanctuaryAir_P')
        self.assertEqual(transition_count(air,'loader'),1)
        self.assertEqual(transition_count(air,'exampleentry'),0)
        self.assertEqual(transition_count(air+log('ExampleEntry','Interlude_P'),'loader'),1)
        self.assertEqual(transition_count(air+log('Loader','Interlude_P'),'loader'),2)

    def test_definition_must_be_unique_registered_and_receiving(self):
        def match():return gt.gt_station(self.sdk,self.gri,'sanctuary')
        self.assertIs(match(),self.station)
        self.station.bSendOnly=True
        self.assertIsNone(match())
        self.station.bSendOnly=False
        self.gri.IsStationInList.return_value=False
        self.assertIsNone(match())
        self.gri.IsStationInList.return_value=True
        self.sdk.find_all.return_value=[self.station,self.station]
        self.assertIsNone(match())
        self.sdk.find_all.return_value=[self.station]
        self.station._path_name=lambda:'GD_Other.Sanctuary'
        self.assertIsNone(match())
        self.assertIsNone(gt.gt_station(self.sdk,self.gri,'SanctuaryAir_P?listen'))

    def test_no_arbitrary_destinations_or_cross_player_requests(self):
        self.pc.WorldInfo.Game=self.game
        args=Obj(InstigatingPlayer=self.pc,StationDefinitionName='SANCTUARY')
        def valid():return gt.gt_match('InitiateTravel',self.game,args,self.pc,self.station)
        self.assertTrue(valid())
        args.StationDefinitionName='Sanctuary?listen'
        self.assertFalse(valid())
        args.StationDefinition=self.station
        self.assertFalse(valid())
        args.StationDefinitionName='None'
        self.assertTrue(valid())
        args.InstigatingPlayer=object()
        self.assertFalse(valid())

    def test_single_fixed_travel_outside_rpc_and_only_on_timer(self):
        self.request()
        self.assertEqual(self.t.phase,'queued')
        self.request()
        self.t.poll(self.w,None,'Engine.Actor:PostBeginPlay')
        self.w.ServerTravel.assert_not_called()
        self.t.poll(self.w,None,'Engine.GameInfo:Timer')
        self.assertTrue(self.t.departed)
        self.request()
        self.t.poll(self.w,None,'Engine.GameInfo:Timer')
        self.w.ServerTravel.assert_called_once_with('SanctuaryAir_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)

    def test_character_is_rechecked_before_travel(self):
        self.request()
        self.t.guest.return_value=None
        self.t.describe=Mock()
        self.t.tick(self.w,None)
        self.w.ServerTravel.assert_not_called()

    def test_only_one_nonseamless_request_to_air(self):
        self.t.reconnect=True
        self.game.bUseSeamlessTravel=True
        self.request()
        self.t.poll(self.w,None,'Engine.GameInfo:Timer')
        self.assertIs(self.game.bUseSeamlessTravel,False)
        self.w.ServerTravel.assert_called_once_with('SanctuaryAir_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)
        self.t.change_map(self.w,'Interlude_P')
        self.assertEqual(self.t.phase,'failed')
        self.assertEqual(self.w.ServerTravel.call_count,1)

    def test_no_reopening_with_early_or_local_player(self):
        with patch.object(gt,'lt_empty',return_value=False):
            self.t.reopen(self.w,None,'sanctuaryair_p')
        self.assertEqual(self.t.phase,'failed')

    def test_cleanup_needs_new_empty_destination_and_valid_signature(self):
        with self.assertRaises(ValueError):gt.GuestTravel(self.t.path,self.loader,cleanup=True)
        self.w.TimeSeconds=7
        self.game.StartGameState=self.gri.StartGameState=2
        self.w.ForceGarbageCollection=Mock()
        fn=Obj(_path_name=lambda:'Engine.WorldInfo:ForceGarbageCollection',
               _properties=lambda:[Obj(Name='bFullPurge',Class=Obj(Name='BoolProperty'),PropertyFlags=128)])
        def attempt(empty,func,reopening=True):
            trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,cleanup=True)
            trial.phase='reopening' if reopening else 'done'
            with patch.object(gt,'lt_empty',return_value=empty),patch.object(gt,'iw_func',return_value=func):
                trial.prepare_empty(self.w,Obj())
            return trial
        self.assertEqual(attempt(False,fn).phase,'failed')
        self.assertEqual(attempt(True,None).phase,'failed')
        self.assertEqual(attempt(True,fn,False).phase,'failed')
        with patch.object(fn,'_properties',return_value=[]):
            self.assertEqual(attempt(True,fn).phase,'failed')
        with patch.object(self.game,'StartGameState',4):
            self.assertEqual(attempt(True,fn).phase,'failed')
        self.w.ForceGarbageCollection.assert_not_called()
        trial=attempt(True,fn)
        self.assertTrue(trial.cleanup_requested)
        trial.prepare_empty(self.w,Obj())
        self.w.ForceGarbageCollection.assert_called_once_with(True)

    def test_missing_cleanup_stops_before_gate(self):
        self.t.phase='reopening'
        self.t.reconnect=self.t.cleanup=True
        self.t.restored=0
        self.game.StartGameState=self.gri.StartGameState=2
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',return_value=6):
            self.t.reopen(self.w,None,'sanctuaryair_p')
        self.assertEqual(self.t.phase,'failed')
        self.t.emit.assert_called_once_with('failed',reason='cleanup_missing')

    def test_network_sample_keeps_only_counts_or_unknown(self):
        self.t.round_trip=True
        self.w.TimeSeconds=10
        def find(cls):
            if cls=='Engine.NetConnection':raise LookupError()
            return iter([Obj(Name='Default__object'),Obj(Name='private_name')])
        self.sdk.find_all.side_effect=find
        self.t.network_counts(self.w,'before_first')
        record=self.t.emit.call_args.kwargs
        self.assertNotIn('private_name',repr(record))
        self.assertIsNone(record['counts']['Engine.NetConnection'])
        self.assertEqual(record['counts']['Engine.NetDriver'],1)
        self.assertTrue(all(v is None or type(v) is int for v in record['counts'].values()))

    def test_ip_comparison_requires_exclusive_active_fallback(self):
        with self.assertRaisesRegex(ValueError,'round trip'):
            gt.GuestTravel(self.t.path,self.loader,lan_ip=True)
        self.t.round_trip=self.t.lan_ip=True
        self.w.TimeSeconds=10
        for fallback,steam,expected in [(1,0,True),(1,1,False),(0,1,False),
                                        (0,0,False),(2,0,False),(1,None,False)]:
            def find(name):
                n={'IpDrv.TcpNetDriver':fallback,
                   'OnlineSubsystemSteamworks.IpNetDriverSteamworks':steam}.get(name,0)
                if n is None:raise LookupError()
                return [Obj(Name='Default__object')]+[Obj(Name='other')]*n
            self.sdk.find_all.side_effect=find
            self.assertIs(self.t.network_counts(self.w,'initial'),expected)

    def test_wrong_driver_keeps_relay_closed_on_either_leg(self):
        self.t.round_trip=self.t.lan_ip=self.t.cleanup=self.t.cleanup_requested=True
        self.t.restored=0
        self.game.StartGameState=self.gri.StartGameState=2
        self.w.TimeSeconds=10
        self.sdk.find_all.return_value=[]
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',return_value=6):
            for leg in (1,2):
                self.t.phase='reopening'
                self.t.leg=leg
                self.t.reopen(self.w,None,gt.GT_MAPS[leg].lower())
                self.assertEqual(self.t.phase,'failed')
                self.t.emit.assert_called_with('failed',reason='driver_mismatch')

    def test_reopening_needs_four_seconds_of_valid_selection(self):
        self.t.phase='reopening'
        self.t.restored=200
        self.t.seed.watch=Obj(guest_counts={'ApplyPlayerSaveGameData':1})
        self.game.StartGameState=self.gri.StartGameState=2
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',side_effect=[203,205]):
            self.t.reopen(self.w,None,'sanctuaryair_p')
            self.assertEqual(self.t.phase,'reopening')
            self.t.reopen(self.w,None,'sanctuaryair_p')
            self.assertEqual(self.t.phase,'rejoining')
        self.t.seed.watch.guest_counts['ApplyPlayerSaveGameData']+=1
        self.assertEqual(self.t.prior_counts['ApplyPlayerSaveGameData'],1)

    def test_delayed_reopen_only_for_first_arrival(self):
        self.t.delay_reopen=True
        self.t.phase='reopening'
        self.t.restored=200
        self.t.seed.watch=Obj(guest_counts={})
        self.game.StartGameState=self.gri.StartGameState=2
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',side_effect=[215.99,216,204]):
            self.t.reopen(self.w,None,'sanctuaryair_p')
            self.assertEqual(self.t.phase,'reopening')
            self.t.reopen(self.w,None,'sanctuaryair_p')
            self.assertEqual(self.t.phase,'rejoining')
            self.t.reloading=True
            self.t.phase='reopening'
            with patch.object(self.t,'check_reloaded') as check:
                self.t.reopen(self.w,None,'sanctuaryair_p')
                check.assert_called_once()

    def test_delayed_reopen_validates_campaign_again(self):
        self.t.delay_reopen=True
        self.t.phase='reopening'
        self.t.restored=0
        self.game.StartGameState=self.gri.StartGameState=2
        self.t.verify.return_value=False
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',return_value=16):
            self.t.reopen(self.w,None,'sanctuaryair_p')
        self.assertEqual(self.t.phase,'failed')

    def test_lost_campaign_blocks_reopening(self):
        self.t.phase='reopening'
        self.t.restored=0
        self.game.StartGameState=self.gri.StartGameState=2
        self.t.verify.return_value=False
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt.time,'monotonic',return_value=6):
            self.t.reopen(self.w,None,'sanctuaryair_p')
        self.assertEqual(self.t.phase,'failed')

    def test_long_empty_check_waits_for_80s_and_confirms_world(self):
        self.loader.route=True
        self.t.reconnect=True
        self.t.phase='done'
        self.t.world_ok=Mock(return_value=True)
        self.game.NumPlayers=0
        self.w._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.game.StartGameState=self.gri.StartGameState=2
        self.w.TimeSeconds=60.16
        engine=Obj(GamePlayers=[])
        with patch.object(gt,'lt_empty',return_value=True),patch.object(gt,'lt_air_layers',return_value=[Obj(bIsVisible=True)]*6):
            self.t.poll(self.w,engine,'Engine.GameInfo:Timer')
            self.assertFalse(self.t.stable)
            self.w.TimeSeconds=81
            self.t.last_health=-100
            self.t.poll(self.w,engine,'Engine.GameInfo:Timer')
            self.assertTrue(self.t.stable)
            self.assertEqual(self.t.emit.call_args.args[0],'empty_stable')
            self.t.verify.assert_called_once()

    def test_round_trip_requires_hard_travel_cleanup_and_empty_session_check(self):
        for route,reconnect,cleanup,keep in ((False,False,False,False),(False,True,False,False),
                                             (True,True,True,False),(False,True,True,True)):
            self.loader.route=route
            with self.assertRaises(ValueError):
                gt.GuestTravel(self.t.path,self.loader,round_trip=True,reconnect=reconnect,
                               cleanup=cleanup,keep_lan=keep)

    def test_return_requires_six_exact_interlude_layers(self):
        layers=[Obj(PackageName='Interlude_'+n,bIsRequestingUnloadAndRemoval=False)
                for n in ('Audio','Combat','Dynamic','Skybox','Light','FX','Px')]
        self.w.StreamingLevels=layers
        self.assertEqual(gt.gt_layers(self.w,'interlude_p'),layers[:6])
        for bad in [layers[:5]+[layers[0],layers[-1]],layers[:6],layers[1:]+[None]]:
            with self.assertRaises(ValueError):
                gt.gt_layers(Obj(StreamingLevels=bad),'interlude_p')
        layers[0].bIsRequestingUnloadAndRemoval=True
        with self.assertRaises(ValueError):
            gt.gt_layers(self.w,'interlude_p')

    def test_selection_rechecks_new_map_and_both_clocks(self):
        trial=self.t
        trial.shortened=False
        trial.round_trip=True
        pri=Obj(ExpLevel=50,Owner=self.pc)
        self.game.CharacterSelectQuickStartTimeInSeconds=5
        self.game.SetStartGameTimer=Mock()
        def check(wall,seconds,player=pri):
            self.w.TimeSeconds=seconds
            with patch.object(gt.time,'monotonic',return_value=wall):
                trial.selection(self.w,'sanctuaryair_p',player,{})
        with patch.object(gt,'gp_timer',return_value=True) as ready:
            check(1,1)
            check(11,10)
            check(12,11,None)
            check(13,12)
            check(22,23)
            ready.return_value=False
            check(23,24)
            self.assertIsNone(trial.eligible_since)
            ready.return_value=True
            check(24,25)
            self.game.SetStartGameTimer.assert_not_called()
            check(34,35)
            check(45,46)
            self.game.SetStartGameTimer.assert_called_once_with(5)

    def test_single_trip_uses_existing_selection_timer_without_wait(self):
        self.t.shortened=False
        self.game.CharacterSelectQuickStartTimeInSeconds=5
        self.game.SetStartGameTimer=Mock()
        with patch.object(gt,'gp_timer',return_value=True):
            self.t.selection(self.w,'sanctuaryair_p',Obj(ExpLevel=50,Owner=self.pc),{})
        self.game.SetStartGameTimer.assert_called_once_with(5)

    def test_round_trip_empty_and_connected(self):
        for guest in (False,True):
            for source_cleanup,purge_window in ((False,False),(True,False),(False,True)):
                with self.subTest(guest=guest,source_cleanup=source_cleanup,purge_window=purge_window):
                    self.simulate_round_trip(guest,source_cleanup,purge_window)
        self.simulate_round_trip(True,False,False,native=True)

    def test_purge_window_rejects_missing_or_changed_interval(self):
        trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,cleanup=True,
                             round_trip=True,purge_window=True)
        trial.leg=2
        trial.phase='done'
        trial.emit=Mock()
        trial.purge_requested_at=(0,4)
        self.w.TimeSeconds=200
        trial.health(self.w,Obj(GamePlayers=[],TimeBetweenPurgingPendingKillObjects=60))
        self.assertEqual(trial.phase,'failed')
        trial.emit.assert_called_with('failed',reason='purge_interval')
        self.assertFalse(trial.stable)

    def test_source_cleanup_refuses_unsafe_or_stale_departure(self):
        for reason in ('source_guest','source_timeout','source_changed','source_check'):
            with self.subTest(reason=reason):
                trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,cleanup=True,
                                     round_trip=True,source_cleanup=True)
                trial.phase='queued'
                trial.emit=Mock()
                trial.cleanup_available=Mock(return_value=True)
                trial.guest=Mock(return_value=None if reason=='source_guest' else self.pc)
                trial.verify=Mock(return_value=reason!='source_check')
                self.game.NumPlayers=1
                self.game.bUseSeamlessTravel=True
                self.w.TimeSeconds=10
                self.w.ForceGarbageCollection=Mock()
                with patch.object(gt.time,'monotonic',return_value=1):
                    trial.depart(self.w,'interlude_p')
                self.assertEqual(trial.phase,'preparing_departure')
                self.w.ForceGarbageCollection.assert_called_once_with(True)
                if reason=='source_changed':self.game.NumPlayers=0
                self.w.TimeSeconds=16
                with patch.object(gt.time,'monotonic',return_value=14 if reason=='source_timeout' else 7):
                    trial.tick(self.w,Obj(GamePlayers=[]))
                trial.emit.assert_called_with('failed',reason=reason)
                self.assertEqual(trial.phase,'failed')
                self.w.ServerTravel.assert_not_called()
                self.assertTrue(self.game.bUseSeamlessTravel)

    def test_source_cleanup_rejects_bad_schema_and_unrequested_travel(self):
        trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,cleanup=True,
                             round_trip=True,source_cleanup=True)
        trial.emit=Mock()
        self.w.ForceGarbageCollection=Mock()
        for phase in ('armed','queued'):
            trial.phase=phase
            with patch.object(gt,'iw_func',return_value=None):
                trial.depart(self.w,'interlude_p')
            trial.emit.assert_called_with('failed',reason='source_precondition')
        self.w.ForceGarbageCollection.assert_not_called()
        self.w.ServerTravel.assert_not_called()

    def test_first_wait_requires_continuous_ready_guest_and_fresh_terminal_request(self):
        trial=self.t
        trial.round_trip=trial.reconnect=trial.cleanup=True
        trial.phase='waiting'
        self.pc.Pawn=Obj(Weapon=object())
        self.game.bUseSeamlessTravel=True
        def tick(wall,seconds):
            self.w.TimeSeconds=seconds
            with patch.object(gt.time,'monotonic',return_value=wall):
                trial.tick(self.w,None)
        tick(1,1)
        self.request()
        tick(41,40)
        self.assertEqual(trial.phase,'waiting')
        self.pc.Pawn.Weapon=None
        tick(42,41)
        self.assertIsNone(trial.ready_since)
        self.pc.Pawn.Weapon=object()
        tick(43,42)
        self.game.NumPlayers=0
        tick(50,49)
        self.game.NumPlayers=1
        tick(51,50)
        tick(90,91)
        self.assertEqual(trial.phase,'waiting')
        tick(91,92)
        self.assertEqual(trial.phase,'armed')
        self.w.ServerTravel.assert_not_called()
        self.request()
        self.assertEqual(trial.phase,'queued')

    def simulate_round_trip(self,guest,source_cleanup,purge_window,native=False):
        clock=100
        self.loader.route=not guest
        self.loader.seed.watch=Obj(guest_counts={})
        trial=gt.GuestTravel(self.t.path,self.loader,reconnect=True,cleanup=True,
                             keep_lan=not guest,round_trip=True,source_cleanup=source_cleanup,
                             purge_window=purge_window,native_rejoin=native)
        trial.phase='armed' if guest else 'dry'
        trial.world_ok=Mock(return_value=True)
        trial.guest=Mock(return_value=self.pc)
        trial.describe=Mock()
        trial.seed.apply=Mock()
        trial.seed.verified=True
        trial.verify=Mock(return_value=True)
        rows=[]
        trial.emit=lambda event,**row:rows.append(dict(event=event,leg=trial.leg,**row))
        def verify_lan(w,stage):
            trial.emit('lan_check',world=gt.lt_package(w),stage=stage)
            return True
        trial.lan_verified=verify_lan
        station=Obj(Name='Interlude',Class=Obj(Name='FastTravelStationDefinition'),bSendOnly=False,
                    _path_name=lambda:'GD_FastTravelStations.Interlude.Interlude')
        self.sdk.find_all.return_value=[self.station,station]
        self.gri.FastTravelLocations=['Sanctuary','Interlude']+list(range(71))
        self.game.NumPlayers=int(guest)
        self.game.bUseSeamlessTravel=True
        self.game.SetStartGameTimer=Mock()
        self.game.CharacterSelectQuickStartTimeInSeconds=5
        self.w.ServerTravel.reset_mock()
        self.w.TimeSeconds=10
        self.w._path_name=lambda:'Interlude_P.TheWorld'
        self.w.ForceGarbageCollection=Mock()
        self.gri.GetCurrPlaythrough=lambda:2
        self.pc.Pawn=Obj(Weapon=object(),GetExpLevel=lambda:50)
        self.gri.PRIArray[0].ExpLevel=50
        self.gri.MissionTracker=Obj(GetActiveMission=lambda:None,bDataValidated=False,MissionList=[1]*287)
        def advance():
            self.game.StartGameState+=1
            self.gri.StartGameState+=1
        self.game.UpdateStartGameState=advance
        def function(obj,name):
            if name=='ForceGarbageCollection':
                return Obj(_path_name=lambda:'Engine.WorldInfo:ForceGarbageCollection',
                           _properties=lambda:[Obj(Name='bFullPurge',Class=Obj(Name='BoolProperty'),PropertyFlags=128)])
            self.assertEqual(name,'UpdateStartGameState')
            return Obj(_path_name=lambda:'WillowGame.WillowGameInfo:UpdateStartGameState',
                       FunctionFlags=0x20002,_properties=lambda:[])
        engine=Obj(GamePlayers=[],TimeBetweenPurgingPendingKillObjects=180 if purge_window else 60)
        probe=Obj(ended=False,frames=[],origin=Obj(stack=[]),previous={'old':1},
                  throws=Obj(frames=[],radii=[],window_left=3,window_end=9)) if guest else None
        def timer():
            trial.poll(self.w,engine,'Engine.GameInfo:Timer')
        def send(definition):
            signal=trial.callback('ServerTeleportPlayerToStation')(self.pc,Obj(StationDefinition=definition),None,None)
            self.assertIs(signal,self.block)
        def empty(w,e,seed,package):
            return not w.Game.NumPlayers and gt.lt_package(w)==package
        with patch.object(gt,'PLAY_PROBE',probe,create=True),patch.object(gt,'lt_empty',side_effect=empty), \
                patch.object(gt,'iw_func',side_effect=function),patch.object(gt,'lt_stations',return_value=True) as stations, \
                patch.object(gt,'gp_timer',return_value=True),patch.object(gt,'iw_remote_pri',return_value=self.gri.PRIArray[0]), \
                patch.object(gt.time,'monotonic',side_effect=lambda:clock):
            if guest:
                send(self.station)
                timer()
            else:
                # The initial departure is requested by LoaderTrial.next_leg.
                self.assertTrue(trial.lan_verified(self.w,'departure'))
                trial.depart(self.w,'interlude_p')
            for leg,target in enumerate(('SanctuaryAir_P','Interlude_P'),1):
                if source_cleanup:
                    self.assertEqual(trial.phase,'preparing_departure')
                    self.assertEqual(self.w.ForceGarbageCollection.call_count,leg*2-1)
                    clock+=6
                    self.w.TimeSeconds+=5
                    timer()
                    self.assertEqual(self.w.ServerTravel.call_count,leg-1)
                    self.w.TimeSeconds+=1
                    timer()
                self.assertEqual((trial.leg,trial.phase),(leg,'travelling'))
                self.assertFalse(trial.cleanup_requested)
                self.assertFalse(trial.shortened)
                self.assertFalse(trial.stable)
                self.assertFalse(self.game.bUseSeamlessTravel)
                self.assertEqual(self.w.ServerTravel.call_count,leg)
                self.w.ServerTravel.assert_called_with(target+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)
                if guest:
                    self.assertTrue(probe.ended)
                    self.assertFalse(probe.previous)
                    self.assertEqual(probe.throws.window_left,0)
                self.w._path_name=lambda target=target:target+'.TheWorld'
                self.w.TimeSeconds=5
                self.game.NumPlayers=0
                self.game.StartGameState=self.gri.StartGameState=0
                self.game.bUseSeamlessTravel=True
                names=['Audio','Combat','Dynamic','Light','FX','Side' if leg==1 else 'Skybox','Px']
                self.w.StreamingLevels=[Obj(PackageName=target[:-2]+'_'+n,bIsRequestingUnloadAndRemoval=False,
                    bShouldBeLoaded=False,bShouldBeVisible=False,bIsVisible=False,LoadedLevel=None) for n in names]
                clock+=5
                timer()
                for layer in self.w.StreamingLevels[:-1]:
                    self.assertTrue(layer.bShouldBeLoaded and layer.bShouldBeVisible)
                    layer.LoadedLevel=object()
                    layer.bIsVisible=True
                self.assertFalse(self.w.StreamingLevels[-1].bShouldBeLoaded)
                timer()
                self.assertEqual(trial.phase,'reopening')
                self.assertTrue(trial.cleanup_requested)
                self.assertEqual(self.w.ForceGarbageCollection.call_count,leg*(1+int(source_cleanup)))
                self.assertEqual(trial.seed.apply.call_count,leg)
                self.assertEqual(stations.call_count,leg)
                clock+=5
                timer()
                if guest:
                    self.assertEqual(trial.phase,'rejoining')
                    self.game.NumPlayers=1
                    timer()
                    self.assertEqual(self.game.SetStartGameTimer.call_count,0 if native else leg-1)
                    clock+=125 if native else 10
                    self.w.TimeSeconds+=125 if native else 10
                    timer()
                    self.assertEqual(self.game.SetStartGameTimer.call_count,0 if native else leg)
                    self.assertIsNone(trial.first)
                    for name in ('ApplyPlayerSaveGameData','ApplyInventorySaveGameData','ApplyWeaponSaveGameData'):
                        trial.seed.watch.guest_counts[name]=leg
                    timer()
                    self.assertIsNone(trial.first)
                    trial.seed.watch.guest_counts['ServerSetSaveGameData']=leg
                    timer()
                    self.assertIsNone(trial.first)
                    trial.seed.watch.guest_counts['ServerItemSaveGameDataCompleted']=leg*2
                    timer()
                    clock+=5
                    self.w.TimeSeconds+=5
                    timer()
                    self.assertFalse(probe.ended)
                    send(station)
                self.assertEqual(trial.phase,'done')
                self.assertEqual(trial.leg,leg)
                clock+=70
                self.w.TimeSeconds=79 if not native else 205
                timer()
                self.assertFalse(trial.stable)
                self.assertEqual(self.w.ServerTravel.call_count,leg)
                clock+=10
                self.w.TimeSeconds=100 if not native else 215
                timer()
                if purge_window and leg==2:
                    self.assertFalse(trial.stable)
                    clock=trial.purge_requested_at[0]+185
                    self.w.TimeSeconds=195
                    timer()
                    self.assertFalse(trial.stable)
                    clock+=6
                    self.w.TimeSeconds=194.99
                    timer()
                    self.assertFalse(trial.stable)
                    clock+=3
                    self.w.TimeSeconds=199
                    timer()
                    self.assertTrue(trial.stable)
                if guest and leg==1:
                    self.assertEqual((trial.phase,trial.leg),('armed',2))
                    send(self.station)
                    self.assertEqual(trial.phase,'armed')
                    send(station)
                    self.assertEqual(trial.phase,'queued')
                    timer()
            self.assertTrue(trial.stable)
            send(self.station)
            timer()
            self.assertEqual((trial.phase,trial.leg),('done',2))
            self.assertEqual(self.w.ServerTravel.call_count,2)
        for event in ('departure','cleanup_requested','reopen','stable' if guest else 'empty_stable'):
            self.assertEqual([r['leg'] for r in rows if r['event']==event],[1,2])
        self.assertEqual([r['event'] for r in rows if r['event'] in ('source_cleanup','source_checked','departure')],
                         (['source_cleanup','source_checked','departure'] if source_cleanup else ['departure'])*2)
        if guest:
            self.assertEqual([r['waited'] for r in rows if r['event']=='quick_start'],[] if native else [10,10])
            self.assertEqual([(r['leg'],r['world']) for r in rows if r['event']=='armed'],[(2,'sanctuaryair_p')])
            start_event='native_countdown' if native else 'quick_start'
            self.assertEqual([(r['leg'],r['world']) for r in rows if r['event']==start_event],
                             [(1,'sanctuaryair_p'),(2,'interlude_p')])
            self.assertEqual([r['leg'] for r in rows if r['event']=='confirmed'],[1,1,2,2])
        else:
            self.assertFalse(any(r['event']=='quick_start' for r in rows))
            self.assertEqual([(r['leg'],r['stage']) for r in rows if r['event']=='lan_check'],
                             [(i,s) for i in (1,2) for s in ('departure','reopen','retained')])

    def test_sustained_requires_both_clocks_and_equipment(self):
        self.t.reconnect=True
        self.t.phase='done'
        self.t.settled_at=100
        self.t.settled_seconds=40
        self.w._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.w.TimeSeconds=125
        self.pc.Pawn=Obj(Weapon=object())
        def check():
            self.t.poll(self.w,Obj(GamePlayers=[]),'Engine.GameInfo:Timer')
            return self.t.stable
        with patch.object(gt,'lt_air_layers',return_value=[Obj(bIsVisible=True)]*6),patch.object(
                gt.time,'monotonic',side_effect=[155,179,182,185,188]):
            self.assertFalse(check())
            self.w.TimeSeconds=63
            self.assertFalse(check())
            self.w.TimeSeconds=130
            self.pc.Pawn.Weapon=None
            self.assertFalse(check())
            self.pc.Pawn.Weapon=object()
            self.game.NumPlayers=0
            self.assertFalse(check())
            self.game.NumPlayers=1
            self.assertTrue(check())
            self.assertEqual(self.t.emit.call_args.args[0],'stable')

    def test_channel_gate_requires_verified_single_empty_reopen(self):
        start=dict(event='departure',destination='SanctuaryAir_P',leg=1)
        ready=dict(event='reopen',world='sanctuaryair_p',verified=True,missions=287,stations=73,local=0,players=0,leg=1)
        self.assertEqual(reconnect_gate([]),'open')
        self.assertEqual(reconnect_gate([start]),'pause')
        self.assertEqual(reconnect_gate([start,ready]),'reopen')
        for k in ready.keys()-{'event'}:
            self.assertEqual(reconnect_gate([start,dict(ready,**{k:None})]),'failed')
        for rows in ([ready],[start,start],[start,ready,start],[start,ready,ready],[start,dict(event='failed')]):
            self.assertEqual(reconnect_gate(rows),'failed')

    def open_log_gate(self):
        rows=[dict(event='registered',guards=6,seamless=True,reconnect=True,
                   protected=False,world='interlude_p'),
              dict(event='station',key='interlude',ok=True),
              dict(event='station',key='sanctuary',ok=True)]
        self.t.path.write_bytes(b''.join(json.dumps(r).encode()+b'\r\n' for r in rows))
        gate=reconnect_log_gate(self.t.path)
        self.assertEqual(gate(),'open')
        return gate

    def test_log_gate_tracks_complete_appends_and_cached_state(self):
        gate=self.open_log_gate()
        for expected,row in [('pause',dict(event='departure',destination='SanctuaryAir_P',leg=1)),
                             ('reopen',dict(event='reopen',world='sanctuaryair_p',verified=True,
                                        missions=287,stations=73,local=0,players=0,leg=1))]:
            with self.t.path.open('ab') as fp:
                fp.write(json.dumps(row).encode()+b'\r\n')
            self.assertEqual(gate(),expected)
            self.assertEqual(gate(),expected)

    def test_log_gate_rejects_missing_truncated_and_rewritten_snapshots(self):
        self.assertEqual(reconnect_log_gate(self.t.path)(),'failed')
        for n in (0,-1,-5):
            gate=self.open_log_gate()
            self.t.path.write_bytes(self.t.path.read_bytes()[:n])
            self.assertEqual(gate(),'failed')
        gate=self.open_log_gate()
        self.t.path.write_bytes(b' '+self.t.path.read_bytes())
        self.assertEqual(gate(),'failed')

    def test_log_gate_never_reuses_open_on_invalid_append(self):
        for suffix in (b'{', b'not-json\n', b'null\n', b'{}\n', b'{"event":"failed"}\n',
                       b'{"event":"monitor","error":"read"}\n', b' '*524288+b'\n'):
            gate=self.open_log_gate()
            with self.t.path.open('ab') as fp:
                fp.write(suffix)
            self.assertEqual(gate(),'failed')

    def test_bad_station_or_guest_never_falls_through_to_native(self):
        self.gri.PRIArray=[]
        self.request()
        self.assertEqual(self.t.phase,'armed')
        self.gri.PRIArray=[Obj(Owner=self.pc)]
        self.station.bSendOnly=True
        self.request()
        self.assertEqual(self.t.phase,'armed')
        self.sdk.find_all.side_effect=ValueError
        self.request()
        self.assertEqual(self.t.phase,'failed')
        self.w.ServerTravel.assert_not_called()

    def test_no_retry_after_journal_mismatch_or_timeout(self):
        self.request()
        self.t.verify.return_value=False
        self.t.tick(self.w,None)
        self.assertEqual(self.t.phase,'failed')
        self.t.verify.return_value=True
        self.request()
        self.t.poll(self.w,None,'Engine.GameInfo:Timer')
        self.w.ServerTravel.assert_not_called()

    def test_test_character_only(self):
        character=dict(owner=True,possessed=True,loaded=True,inventory_manager=True,inventory_head=True,
                       shield_capacity_positive=True,saving=False,mode=2,pri_level=50,level=50,save_level=50)
        self.assertTrue(gt.gt_ready(character))
        for key in character:self.assertFalse(gt.gt_ready(dict(character,**{key:None})))
        self.assertFalse(gt.gt_ready(dict(character,level=1)))
        self.assertFalse(gt.gt_ready(dict(character,saving=True)))

    def test_return_station_needs_second_client_request(self):
        self.t.leg=2
        self.w._path_name=lambda:'SanctuaryAir_P.TheWorld'
        self.request()
        self.assertEqual(self.t.phase,'armed')
        self.station.Name='Interlude'
        self.station._path_name=lambda:'GD_FastTravelStations.Interlude.Interlude'
        self.gri.FastTravelLocations.append('Interlude')
        self.request()
        self.t.tick(self.w,None)
        self.w.ServerTravel.assert_called_once_with('Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)

    def test_arrival_requires_six_visible_layers_and_two_checks(self):
        layers=[Obj(PackageName='SanctuaryAir_'+n,bIsRequestingUnloadAndRemoval=False,
                    bShouldBeVisible=False,bShouldBeLoaded=False,bIsVisible=False,LoadedLevel=None)
                for n in ('audio','combat','dynamic','fx','light','side')]
        self.w.StreamingLevels=layers
        self.w.TimeSeconds=10
        self.gri.MissionTracker=Obj(GetActiveMission=lambda:None,bDataValidated=False,MissionList=[1]*287)
        self.gri.GetCurrPlaythrough=lambda:2
        self.gri.FastTravelLocations=list(range(73))
        self.t.describe=Mock()
        self.t.world_ok=Mock(return_value=True)
        self.t.seed.apply=Mock()
        self.t.seed.verified=True
        self.t.phase='travelling'
        self.t.layers_requested=False
        self.t.first=None
        self.pc.Pawn=Obj(Weapon=object(),GetExpLevel=lambda:50)
        def land():self.t.arrive(self.w,Obj(GamePlayers=[]),'sanctuaryair_p')
        with patch.object(gt,'lt_stations',return_value=True):
            land()
            self.assertTrue(all(x.bShouldBeLoaded and x.bShouldBeVisible for x in layers))
            for layer in layers:
                land()
                self.t.seed.apply.assert_not_called()
                layer.bIsVisible=True
                layer.LoadedLevel=object()
            land()
            self.t.seed.apply.assert_called_once_with(self.gri,self.gri.MissionTracker,inherited_mode=True)
            self.assertEqual(self.t.phase,'settling')
            land()
            land()
            self.assertEqual(self.t.leg,1)
            self.t.first-=5
            self.w.TimeSeconds+=5
            land()
            self.assertEqual((self.t.leg,self.t.phase),(2,'armed'))
            self.t.seed.apply.assert_called_once()
            self.w.ServerTravel.assert_not_called()

    def test_failure_does_not_repeat_departure(self):
        self.request()
        self.t.since-=9
        self.t.tick(self.w,None)
        self.assertEqual(self.t.phase,'failed')
        self.w.ServerTravel.assert_not_called()

    def test_isolated_dry_run_never_reacts_to_guest_requests(self):
        self.loader.route=True
        self.request()
        self.assertEqual(self.t.phase,'armed')
        self.w.ServerTravel.assert_not_called()

    def test_production_lab_guard_never_schedules_a_known_crash(self):
        fresh=gt.GuestTravel(self.t.path,self.loader)
        fresh.phase='armed'
        fresh.request=Mock()
        for name in gt.GT_GUARDS:
            result=fresh.callback(name)(self.pc,Obj(StationDefinition=self.station),None,None)
            self.assertIs(result,self.block)
        fresh.request.assert_not_called()
        fresh.poll(self.w,None,'Engine.GameInfo:Timer')
        self.assertFalse(fresh.departed)
        fresh.depart(self.w,'interlude_p')
        self.w.ServerTravel.assert_not_called()

    def test_external_target_never_passes_to_relative_travel(self):
        for invalid in ('','Loader','Interlude_P?listen','Sanctuary_P','127.0.0.1'):
            with self.assertRaises(ValueError):self.t.change_map(self.w,invalid)
        self.w.ServerTravel.assert_not_called()

    def test_engine_failure_does_not_fall_back_to_original_terminal(self):
        self.t.emit.side_effect=OSError
        self.request()
        self.assertEqual(self.t.phase,'failed')
        self.w.ServerTravel.assert_not_called()

    def test_foot_and_save_guards(self):
        # Exercise the actual controller checks, without calling the engine.
        del self.t.guest
        self.t.world_ok=Mock(return_value=True)
        self.t.seed.verified=True
        self.gri.MissionTracker=Obj(bDataValidated=True)
        self.gri.GetCurrPlaythrough=lambda:2
        self.gri.StartGameState=self.game.StartGameState=4
        self.gri.ActiveDuels=[]
        self.gri.PotentialDuels=[]
        pri=self.gri.PRIArray[0]
        pri.InjuredState=pri.InjuredDeadState=False
        self.pc.bReturningToMenu=self.pc.bTeleporterRestricted=self.pc.bUsingVehicleSpawnStation=False
        self.pc.TradeManager=None
        self.pc.Pawn=Obj(Class=Obj(Name='WillowPlayerPawn'),InjuredState=False,GetHealth=lambda:2)
        character=dict(owner=True,possessed=True,loaded=True,inventory_manager=True,inventory_head=True,
                       shield_capacity_positive=True,saving=False,mode=2,pri_level=50,level=50,save_level=50)
        with patch.object(gt,'iw_remote_pri',return_value=pri),patch.object(gt,'iw_character',return_value=character):
            self.assertIs(self.t.guest(self.w,None),self.pc)
            for obj,name,bad in ((self.pc,'bReturningToMenu',True),(self.pc,'TradeManager',object()),
                                 (pri,'InjuredState',True),(self.gri,'ActiveDuels',[True]),
                                 (self.pc.Pawn.Class,'Name','WillowVehicle'),(self.pc.Pawn,'GetHealth',lambda:0)):
                with patch.object(obj,name,bad):
                    self.assertIsNone(self.t.guest(self.w,None))
            character['saving']=True
            self.assertIsNone(self.t.guest(self.w,None))

    def test_no_overwrite_of_existing_world_data(self):
        self.t.phase='travelling'
        self.t.describe=Mock()
        self.t.world_ok=Mock(return_value=True)
        self.w.StreamingLevels=[Obj(bShouldBeVisible=True,LoadedLevel=object(),bIsVisible=True)]*6
        self.gri.GetCurrPlaythrough=lambda:2
        self.gri.MissionTracker=Obj(bDataValidated=True)
        self.t.seed.apply=Mock()
        self.t.seed.snapshot=Mock()
        self.t.seed.verified=False
        self.t.arrive(self.w,None,'interlude_p')
        self.t.seed.apply.assert_not_called()
        self.assertEqual(self.t.phase,'failed')


class DustRecoveryTests(unittest.TestCase):
    """Reproduce the observed 2→3→4 start phases without a controller left behind."""
    def setUp(self):
        for control in (patch.object(gt.time,'monotonic',side_effect=lambda:self.now),
                        patch.object(gt,'LAN',Obj(campaign_level=50),create=True),
                        patch.object(gt,'lan_campaign_readback',return_value={'verified':True}),
                        patch.object(gt,'gp_timer',return_value=False)):
            control.start()
            self.addCleanup(control.stop)
        self.prepare()

    def prepare(self):
        self.now=100
        self.settings=Obj(Class=Obj(Name='WillowOnlineGameSettings'),bIsLanMatch=True,bIsDedicated=True,
                          bAllowJoinInProgress=True,bShouldAdvertise=True,NumPublicConnections=1,
                          NumPrivateConnections=0,NumOpenPublicConnections=1)
        interface=Obj(LanAnnouncePort=14001,LanBeaconState=1,GetGameSettings=Mock(return_value=self.settings))
        gri=Obj(PRIArray=[],StartGameState=2,OverpowerLevelModifier=0,GetCurrPlaythrough=lambda:2,
                FastTravelLocations=list(range(73)))
        game=Obj(Class=Obj(Name='WillowCoopGameInfo'),GameReplicationInfo=gri,StartGameState=2,
                 GameInterface=interface,PlayerReplicationInfoClass=Obj(ClassDefaultObject=Obj(SessionName='Game')),
                 NumPlayers=0,MaxPlayers=1,bUseSeamlessTravel=True,SetStartGameTimer=Mock(),UpdateStartGameState=Mock())
        self.w=Obj(Game=game,GRI=gri,NetMode=1,TimeSeconds=8,PreparingLevelNames=[],CommittedPersistentLevel=None,
                   bStartup=False,bBegunPlay=True,IsPreparingMapChange=lambda:False,IsInSeamlessTravel=lambda:False,
                   _path_name=lambda:'Interlude_P.TheWorld',ServerTravel=Mock(),ForceGarbageCollection=Mock())
        self.w.StreamingLevels=[Obj(PackageName='Interlude_'+name,bIsRequestingUnloadAndRemoval=False,
                                     bShouldBeVisible=name!='Px',LoadedLevel=object(),bIsVisible=name!='Px')
                                for name in ('Audio','Combat','Light','FX','Dynamic','Skybox','Px')]
        gri.MissionTracker=Obj(WorldInfo=self.w,bDataValidated=True,bDeleteMe=False,MissionList=[1]*287)
        self.engine=Obj(GamePlayers=[],DLCEnumerator=Obj(NamedDLCCompatibilityBundles=[1]*21),
                        DLCManager=Obj(InstalledContent=[1]*36,RejectedContent=[],bDlcEnumOutstanding=False,
                                       HasCompatibilityData=lambda:True,NeedsCompatibilityPack=lambda:False))
        self.watch=Obj(admission=2,guest_counts={k:2 for k in gt.GT_TRANSFER+gt.GT_PUBLISHED})
        seed=Obj(target='interlude_p',seed=dict(mode=2,complete=True,missions=[1]*287),
                 sdk=Obj(find_all=Mock(return_value=[])),watch=self.watch,verified=True)
        self.loader=Obj(seed=seed,route=False,complete=True,stations=[1]*73,phase='retained',failed=False)
        t=self.t=gt.GuestTravel(None,self.loader,reconnect=True,round_trip=True,cleanup=True,
                               native_rejoin=True,recover_dust=True)
        t.started_legs=t.leg=2
        t.return_ready=t.cleanup_requested=True
        t.phase='reopening'
        t.since=85
        t.restored=95
        t.first=None
        t.layers_requested=True
        t.describe=Mock()
        t.verify=Mock(return_value=True)
        self.rows=[]
        t.emit=lambda event,**row:self.rows.append(dict(event=event,leg=t.leg,**row))
        self.poll()
        self.assertEqual(t.recovery,'automatic_wait')

    def poll(self,seconds=0,event='Engine.GameInfo:Timer'):
        self.now+=seconds
        self.w.TimeSeconds+=seconds
        self.t.poll(self.w,self.engine,event)

    def login(self):
        self.watch.admission+=1
        self.poll(1,'begin/Engine.GameInfo:PreLogin')
        self.pc=Obj(WorldInfo=self.w,Pawn=None,bReturningToMenu=False)
        self.pri=Obj(Owner=self.pc,ExpLevel=50,bIsSaving=False,bSaveGameLoaded=False)
        self.pc.PlayerReplicationInfo=self.pri
        self.w.GRI.PRIArray=[self.pri]
        self.w.Game.NumPlayers=1
        self.poll(2,'WillowGame.WillowCoopGameInfo:PostLogin')
        for name in gt.GT_PUBLISHED:self.watch.guest_counts[name]+=1

    def logout(self):
        self.w.Game.StartGameState=self.w.GRI.StartGameState=3
        self.poll(119,'begin/WillowGame.WillowCoopGameInfo:Logout')
        self.w.Game.NumPlayers=0
        self.poll(.05,'WillowGame.WillowCoopGameInfo:Logout')
        self.w.GRI.PRIArray=[]
        self.w.Game.StartGameState=self.w.GRI.StartGameState=4

    def ready(self):
        self.login()
        self.logout()
        self.poll(1)
        self.poll(3)
        self.assertEqual(self.t.recovery,'manual_wait')

    def test_explicit_recovery_only(self):
        for opts in ({},dict(native_rejoin=True),dict(round_trip=True,reconnect=True,cleanup=True)):
            with self.assertRaises(ValueError):
                gt.GuestTravel(None,self.loader,recover_dust=True,**opts)
        self.loader.route=True
        with self.assertRaises(ValueError):
            gt.GuestTravel(None,self.loader,reconnect=True,round_trip=True,cleanup=True,
                           keep_lan=True,native_rejoin=True,recover_dust=True)

    def test_one_manual_reentry_needs_fresh_application_and_stability(self):
        self.ready()
        self.assertEqual(self.rows[-1],dict(event='recovery_ready',leg=2,world='interlude_p',
            seconds=round(self.w.TimeSeconds,3),verified=True,local=0,players=0,missions=287,
            stations=73,level=50,game_state=4,gri_state=4,lan=True,open_slots=1))
        self.poll(70)
        self.login()
        self.pc.Pawn=Obj(Weapon=object(),GetExpLevel=lambda:50)
        self.t.guest=Mock(return_value=self.pc)
        self.poll(120)
        for name in gt.GT_TRANSFER:
            self.assertIsNone(self.t.first)
            self.watch.guest_counts[name]+=1
            self.poll()
        self.assertIsNotNone(self.t.first)
        self.poll(4)
        self.assertEqual(self.t.phase,'done')
        self.poll(77)
        self.assertTrue(self.t.stable)
        self.t.request('InitiateTravel',None,None)
        self.assertEqual([x['event'] for x in self.rows if x['event'] in
                         ('recovery_ready','confirmed','settled','stable','blocked')],
                         ['recovery_ready','confirmed','confirmed','settled','stable','blocked'])
        self.w.Game.SetStartGameTimer.assert_not_called()
        self.w.Game.UpdateStartGameState.assert_not_called()
        self.w.ServerTravel.assert_not_called()
        self.w.ForceGarbageCollection.assert_not_called()

    def test_failed_third_login_must_be_unambiguous(self):
        for key in gt.GT_PARTIAL+gt.GT_PUBLISHED:
            with self.subTest(key=key):
                self.prepare()
                self.login()
                if key in gt.GT_PARTIAL:self.watch.guest_counts[key]=self.watch.guest_counts.get(key,0)+1
                else:self.watch.guest_counts[key]-=1
                self.logout()
                self.assertEqual(self.t.phase,'failed')
        for key,value in (('ExpLevel',1),('bSaveGameLoaded',True),('bIsSaving',True)):
            self.prepare()
            self.login()
            setattr(self.pri,key,value)
            self.logout()
            self.assertEqual(self.t.phase,'failed')
        for bad in ('pawn','restart','confirmed','voluntary'):
            self.prepare()
            self.login()
            if bad=='pawn':self.pc.Pawn=object()
            if bad=='restart':self.poll(1,'begin/Engine.GameInfo:RestartPlayer')
            if bad=='confirmed':self.t.first=self.now
            if bad=='voluntary':self.pc.bReturningToMenu=True
            self.logout()
            self.assertEqual(self.t.phase,'failed')

    def test_wait_for_cleanup_valid_session_and_two_empty_readbacks(self):
        self.login()
        self.logout()
        self.t.sdk.find_all.return_value=[Obj(Name='PendingController')]
        self.poll(49)
        self.poll(1)
        self.t.sdk.find_all.return_value=[]
        self.settings.NumOpenPublicConnections=0
        self.poll(3)
        self.poll(1)
        self.settings.NumOpenPublicConnections=1
        self.poll(3)
        self.w.StreamingLevels[0].bIsVisible=False
        self.poll(3)
        self.w.StreamingLevels[0].bIsVisible=True
        self.poll(3)
        self.assertFalse(self.t.recovery_used)
        self.poll(3)
        self.assertTrue(self.t.recovery_used)
        self.assertEqual([r['reason'] for r in self.rows if r['event']=='recovery_wait'],
                         ['empty_objects','lan','second_readback','layers','second_readback'])

    def test_wait_reasons_follow_state_without_repeating(self):
        self.login()
        self.logout()
        for obj,key,value in ((self.engine.DLCManager,'RejectedContent',[1]),
                              (self.w.GRI,'StartGameState',3),
                              (self.w.GRI.MissionTracker,'bDataValidated',False)):
            with patch.object(obj,key,value):
                self.poll(2)
                self.poll(2)
        self.assertEqual([r['reason'] for r in self.rows if r['event']=='recovery_wait'],
                         ['world','start_state','journal'])
        self.assertFalse(self.t.recovery_used)

    def test_no_extension_without_matching_logout_and_no_retry(self):
        self.login()
        self.w.Game.NumPlayers=0
        self.w.GRI.PRIArray=[]
        self.poll(246)
        self.assertEqual(self.t.phase,'rejoining')
        self.poll(2)
        self.assertEqual(self.t.phase,'failed')
        self.assertFalse(self.t.recovery_used)
        self.prepare()
        self.ready()
        self.poll(264)
        self.assertEqual(self.t.phase,'rejoining')
        self.poll(2)
        self.assertEqual(self.t.phase,'failed')
        self.prepare()
        self.ready()
        self.login()
        self.logout()
        self.assertEqual(self.t.phase,'failed')
        self.assertEqual(sum(r['event']=='recovery_ready' for r in self.rows),1)

    def test_no_stale_or_foreign_session_after_logout(self):
        for bad in ('map','clock','extra_login','late_item','campaign','invalid_lan','invalid_dlc'):
            with self.subTest(bad=bad):
                self.prepare()
                self.login()
                self.logout()
                if bad=='map':self.w._path_name=lambda:'SanctuaryAir_P.TheWorld'
                if bad=='clock':self.w.TimeSeconds=0
                if bad=='extra_login':self.login()
                if bad=='late_item':self.watch.guest_counts['ServerSetItemSaveGameData']=1
                if bad=='campaign':self.t.verify.return_value=False
                if bad=='invalid_lan':self.settings.bIsDedicated=False
                if bad=='invalid_dlc':self.engine.DLCManager.RejectedContent=[1]
                self.poll(1)
                self.poll(3)
                self.poll(81)
                self.assertEqual(self.t.phase,'failed')
                self.assertFalse(self.t.recovery_used)
