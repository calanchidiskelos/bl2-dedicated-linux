"""Synthetic tests for the one-guest Interlude gameplay probe."""
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace as Obj
import json
import sys
import tempfile
import time
import unittest

import lab
from play_probe import PlayProbe, gp_timer, gp_dist, gp_guest, gp_stations


class GameplayTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file=Path(tmp.name)/'observer.jsonl'
        self.events=dict(ClientPublishCachedSaveGameToPRI=1,ServerUpdatePRIWithSaveGame=1,
                         ServerRequestMissionData=1,ClientValidateMissionData=1)
        self.probe=PlayProbe(self.file,Obj(start=time.monotonic(),guest_counts=self.events))
        self.probe.registered=True
        self.pri=Obj(ExpLevel=51,bSaveGameLoaded=False,bIsSaving=False)
        self.gri=Obj(StartGameState=2,StartGameTimer=90,PRIArray=[self.pri])
        self.timer=Mock(_func=Obj(_path_name=lambda:'WillowGame.WillowGameInfo:SetStartGameTimer',
                       FunctionFlags=0x20002,_properties=lambda:[Obj(Name='Value',PropertyFlags=128)]))
        self.game=Obj(NumPlayers=1,MaxPlayers=1,Class=Obj(Name='WillowCoopGameInfo'),
                      GameReplicationInfo=self.gri,CharacterSelectQuickStartTimeInSeconds=5,
                      StartGameState=2,StartGameTimer=90,SetStartGameTimer=self.timer)
        self.world=Obj(NetMode=1,Game=self.game,GRI=self.gri,TimeSeconds=17,PreparingLevelNames=[],
                       _path_name=lambda:'Interlude_P.TheWorld')
        self.engine=Obj(GamePlayers=[])
        self.pc=Obj(Pawn=None,PlayerReplicationInfo=self.pri,WorldInfo=self.world,bDeleteMe=False,
                    Class=Obj(Name='WillowPlayerController'))
        self.pri.Owner=self.pc
        self.seed=Obj(verified=True,recheck=None)

    def test_quick_timer_once_only(self):
        for _ in range(3):self.probe.poll(self.world,self.engine,self.seed)
        self.timer.assert_called_once_with(5)

    def test_guest_station_telemetry_only_returns_counts_and_flags(self):
        self.pc.ActivatedTeleportersList=['private']
        self.pc.bUsingFastTravelStation=True
        self.gri.FastTravelLocations=['Sanctuary','Interlude','DLC_PLACE']
        self.gri.FastTravelLocationsBitfield=[3,8]
        self.pc.ServerTeleportPlayerToStation=Mock()
        observed=gp_stations(self.world,self.pc)
        self.assertEqual(observed,dict(entries=3,sanctuary=True,interlude=True,bits=3,using=True,
                                      restricted=None,personal_count=1,attempted=None))
        self.pc.ServerTeleportPlayerToStation.assert_not_called()

    def test_no_shortcut_before_genuine_reply(self):
        for omit in self.events:
            subset={k:1 for k in self.events if k!=omit}
            self.assertFalse(gp_timer(self.world,self.pc,subset))
        for obj,key,value in ((self.pc,'Pawn',Obj()),(self.pri,'bIsSaving',True),
                    (self.gri,'StartGameState',1),(self.game,'StartGameState',3),
                    (self.game,'StartGameTimer',4),(self.gri,'StartGameTimer',60),
                    (self.game,'CharacterSelectQuickStartTimeInSeconds',1),
                    (self.timer._func,'FunctionFlags',0)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.assertFalse(gp_timer(self.world,self.pc,self.events))

    def test_only_one_remote_test_guest(self):
        self.assertIs(gp_guest(self.world,self.engine),self.pc)
        for obj,key,value in ((self.engine,'GamePlayers',[1]),(self.pri,'ExpLevel',1),
                    (self.pc,'bDeleteMe',True),(self.game,'NumPlayers',2),(self.gri,'PRIArray',[]),
                    (self.game,'MaxPlayers',4),(self.world,'NetMode',2)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.assertIsNone(gp_guest(self.world,self.engine))

    def test_loader_guest_requires_confirmed_stable_level(self):
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.StreamingLevels=[1]
        self.assertIsNone(gp_guest(self.world,self.engine))
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel')
        self.assertIs(gp_guest(self.world,self.engine),self.pc)
        for key,value in (('PreparingLevelNames',['Other']),('StreamingLevels',[]),('NetMode',2),
                          ('CommittedPersistentLevel',Obj(_path_name=lambda:'Other.TheWorld'))):
            with self.subTest(key=key),patch.object(self.world,key,value):
                self.assertIsNone(gp_guest(self.world,self.engine))
                self.probe.poll(self.world,self.engine,self.seed)
                self.timer.assert_not_called()

    def test_distances_only(self):
        self.assertEqual(gp_dist(Obj(X=0,Y=0,Z=0),Obj(X=3,Y=4,Z=0)),5)
        self.assertIsNone(gp_dist(Obj(X=0,Y=0,Z=0),Obj(X=float('inf'),Y=1,Z=1)))
        self.assertIsNone(gp_dist(None,None))
        gun=Obj(WorldInfo=self.world)
        self.pc.Pawn=Obj(Controller=self.pc,Weapon=gun,Location=Obj(X=10000,Y=12,Z=0))
        action=self.probe.after('WillowWeapon','InstantFireStartTrace')
        action(gun,Obj(),Obj(X=10003,Y=16,Z=0),None)
        self.assertEqual(json.loads(self.file.read_text())['origin_from_pawn'],5)
        self.assertNotIn('10003',self.file.read_text())
        # SimpleNamespace compares by value, unlike two distinct Unreal actors.
        action(Obj(WorldInfo=self.world,Instigator=object()),Obj(),None,None)
        self.assertEqual(self.probe.counts['InstantFireStartTrace'],1)

    def shot_setup(self):
        hooks={}
        api=Obj(Type=Obj(PRE='pre',POST='post',POST_UNCONDITIONAL='exit'),
                add_hook=lambda path,kind,_id,fn:hooks.update({(path.split(':')[-1],kind):fn}))
        self.probe.watch.sdk=Obj(hooks=api)
        self.probe.register()
        self.gun=Obj(WorldInfo=self.world,_path_name=lambda:'private.weapon')
        self.pc.Pawn=Obj(Weapon=self.gun,Controller=self.pc,Location=self.vec(0),
                         _path_name=lambda:'private.pawn')
        def emit(name,phase,value=None):
            self.assertIsNone(hooks[name,phase](self.gun,Obj(StartFireLoc=value),value,None))
        return emit

    @staticmethod
    def vec(x):
        return Obj(X=157031+x,Y=0,Z=0)

    def samples(self):
        return [r for r in map(json.loads,self.file.read_text().splitlines()) if r.get('shot_sample')]

    def test_paired_origin_and_displacement(self):
        emit=self.shot_setup()
        self.gun.CachedMuzzleLocation=self.vec(80)
        self.gun.CachedMuzzleLocationFrameNumber=482600
        self.gun.CachedMuzzleLocationMesh=object()
        for offset in (0,500):
            self.pc.Pawn.Location.X=157031+offset
            emit('FireAmmunition','pre')
            emit('InstantFireStartTrace','post',self.vec(offset+60))
            emit('SharedFireAmmunition','pre')
            emit('GetAdjustedAim','post',self.vec(offset+61))
            emit('ProjectileDefinitionFire','pre')
            emit('GetPhysicalFireStartLoc','post',self.vec(81))
            emit('ProjectileDefinitionFire','exit',Obj(Location=self.vec(82)))
            emit('SharedFireAmmunition','exit')
            emit('FireAmmunition','exit')
        first,last=self.samples()
        self.assertNotIn('pawn_movement',first)
        self.assertEqual((first['spawn_from_trace'],first['spawn_from_aim']),(22,21))
        self.assertEqual((last['spawn_from_muzzle'],last['spawn_from_physical']),(2,1))
        self.assertEqual((last['pawn_movement'],last['physical_movement'],last['muzzle_movement']),(500,0,0))
        self.assertTrue(last['same_muzzle_frame'] and last['muzzle_mesh'])
        self.assertNotRegex(self.file.read_text(),r'private|157031|482600')

    def test_nested_missing_changed_and_capped(self):
        emit=self.shot_setup()
        shot='ProjectileDefinitionFire'
        emit(shot,'pre')
        emit('InstantFireStartTrace','post',self.vec(12))
        emit(shot,'pre')
        emit(shot,'exit')
        emit(shot,'exit',Obj(Location=self.vec(18)))
        self.gun._path_name=lambda:'private.another_weapon'
        for _ in range(20):
            emit(shot,'pre')
            emit(shot,'exit',Obj(Location=self.vec(9)))
        samples=self.samples()
        self.assertEqual(len(samples),12)
        self.assertIsNone(samples[0]['trace_from_pawn'])
        self.assertEqual(samples[1]['spawn_from_trace'],6)
        self.assertNotIn('pawn_movement',samples[2])
        self.assertIsNone(samples[2]['spawn_from_muzzle'])
        self.assertFalse(self.probe.frames or self.probe.previous)

    def test_shot_rejects_non_dedicated_or_wrong_guest(self):
        emit=self.shot_setup()
        for obj,key,value in ((self.world,'NetMode',2),(self.pri,'ExpLevel',1),
                               (self.game,'NumPlayers',2),(self.pc.Pawn,'Weapon',None)):
            with patch.object(obj,key,value):
                emit('ProjectileDefinitionFire','pre')
                emit('ProjectileDefinitionFire','exit',Obj(Location=self.vec(10)))
        self.assertFalse(self.samples() or self.probe.frames)

    def test_tracking_does_not_override_or_advance(self):
        mission=Obj(_path_name=lambda:'ref.m',ObjectiveDefs=[])
        seed=Obj(seed=dict(active='ref.m',missions=[dict(name='ref.m',status=1)]),
                 locate=lambda _: [mission])
        args=['InMission','bFromActivation','WillowPC']
        track=Mock(_func=Obj(_path_name=lambda:'WillowGame.MissionTracker:SetActiveMission',
                       _properties=lambda:[Obj(Name=n,PropertyFlags=128) for n in args]))
        tracker=Obj(GetMissionStatus=lambda _:1,GetActiveMission=lambda:object(),SetActiveMission=track)
        self.gri.MissionTracker=tracker
        self.probe.journal(self.world,self.pc,seed)
        track.assert_not_called()
        tracker.GetActiveMission=lambda:None
        self.probe.tracking=False
        for _ in range(2):self.probe.journal(self.world,self.pc,seed)
        track.assert_called_once_with(mission,False,self.pc)

    def test_cli_must_specify_selection_and_guest(self):
        for option in ([],['--campaign-guest'],['--join-flow=selection']):
            with patch.object(sys,'argv',['lab.py','.','steam-travel','--play-probe',*option]):
                with self.assertRaisesRegex(SystemExit,'Play probe'):lab.main()
