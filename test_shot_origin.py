"""Replay stock weapon callbacks with synthetic objects. Never launch Steam."""
import json
import unittest
from contextlib import nullcontext
from types import SimpleNamespace as Obj
from unittest.mock import patch, Mock

import test_play_probe
from play_probe import PlayProbe


class OriginTests(unittest.TestCase):
    def setUp(self):
        test_play_probe.GameplayTests.setUp(self)
        self.registry={}
        def bind(name,phase,ident,fn):
            if ident.startswith('bl2_shot.'):self.registry[name.split(':')[-1],phase]=fn
            return True
        self.api=Obj(Type=Obj(PRE=0,POST=1,POST_UNCONDITIONAL=2),add_hook=bind,
                     Block=object(),prevent_hooking_direct_calls=nullcontext)
        watch=self.probe.watch
        watch.sdk=Obj(hooks=self.api,find_object=lambda *args:self.engine,make_struct=lambda name:Obj())
        self.probe=PlayProbe(self.file,watch,fix_origin=True)
        self.probe.register()
        self.origin=self.probe.origin
        self.assertTrue(self.origin.ready and self.probe.tracking)
        self.events['ApplyInventorySaveGameData']=1
        self.gri.StartGameState=self.game.StartGameState=4
        self.pri.bSaveGameLoaded=True
        self.gun=Obj(WorldInfo=self.world,bDeleteMe=False,_path_name=lambda:'gun')
        self.pc.Pawn=Obj(WorldInfo=self.world,bDeleteMe=False,Controller=self.pc,Weapon=self.gun,
                          Class=Obj(Name='WillowPlayerPawn'),Location=self.vec(0),_path_name=lambda:'pawn')
        self.args=Obj(AimDir=self.vec(1),StartFireLoc=self.vec(62))
        self.native=Mock(return_value=self.vec(1700))
        self.rocket,self.light=self.origin.scopes

    @staticmethod
    def vec(x):
        return Obj(X=20000+x,Y=800,Z=300)

    def call(self,name,phase=0,ret=None):
        return self.registry[name,phase](self.gun,self.args,ret,self.native)

    def begin(self,name):
        self.call(name)
        self.call('InstantFireStartTrace',1,self.vec(62))
        self.call('GetAdjustedAim',1)

    def physical(self):
        return self.call('GetPhysicalFireStartLoc')

    def test_comparison_same_shot(self):
        self.begin(self.rocket)
        signal,point=self.physical()
        self.assertIs(signal,self.api.Block)
        self.assertEqual(point,self.vec(62))
        self.assertIsNot(point,self.args.StartFireLoc)
        self.native.assert_called_once_with(self.args.AimDir)
        self.call(self.rocket,2,Obj(Location=point))
        self.assertIsNone(self.physical())
        record=json.loads(self.origin.path.read_text().splitlines()[-1])
        self.assertEqual(record['spawn_trace_gap'],0)
        self.assertEqual(record['native_distance'],1700)
        self.assertNotIn('20062',self.origin.path.read_text())

    def test_pellets_and_nested_calls(self):
        self.begin(self.light)
        self.call(self.rocket)
        self.assertIsNone(self.physical())
        self.call(self.rocket,2)
        for _ in range(4):self.assertEqual(self.physical()[1],self.vec(62))
        self.call(self.light,2)
        self.assertIsNone(self.physical())
        self.assertEqual(self.origin.total,4)
        self.native.assert_called_once()

    def test_never_correct_outside_fixture(self):
        self.begin(self.light)
        for obj,key,value in ((self.pc,'Pawn',None),(self.game,'StartGameState',2),
               (self.pri,'ExpLevel',1),(self.pri,'bSaveGameLoaded',False),
               (self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),(self.game,'NumPlayers',2),
               (self.gun,'bDeleteMe',True),(self.pc.Pawn,'Location',self.vec(300)),
               (self.pc.Pawn,'Weapon',None),(self.probe,'ended',True)):
            with self.subTest(key=key),patch.object(obj,key,value):self.assertIsNone(self.physical())
        for x in (1000,float('nan'),float('inf')):
            self.call('InstantFireStartTrace',1,self.vec(x))
            self.args.StartFireLoc=self.vec(x)
            self.call('GetAdjustedAim',1)
            self.assertIsNone(self.physical())
        self.native.assert_not_called()

    def test_no_override_if_trace_and_aim_diverge(self):
        self.args.StartFireLoc=self.vec(90)
        self.begin(self.rocket)
        self.assertIsNone(self.physical())
        self.native.assert_not_called()

    def test_correction_outlives_samples(self):
        for _ in range(25):
            self.begin(self.rocket)
            self.assertEqual(self.physical()[1],self.vec(62))
            self.call(self.rocket,2)
        self.assertEqual(self.origin.total,25)
        self.assertEqual(self.native.call_count,16)

    def test_wait_for_queued_hooks(self):
        self.api.add_hook=lambda *args:False
        self.api.has_hook=lambda *args:False
        probe=PlayProbe(self.file,self.probe.watch,fix_origin=True)
        probe.register()
        self.assertFalse(probe.origin.ready)
        self.api.has_hook=lambda *args:True
        probe.origin.confirm()
        self.assertTrue(probe.origin.ready)

    def test_snapshot_is_independent_of_callback_storage(self):
        self.call(self.light)
        transient=self.vec(62)
        self.call('InstantFireStartTrace',1,transient)
        transient.X+=2000
        self.call('GetAdjustedAim',1)
        self.assertEqual(self.physical()[1],self.vec(62))

    def test_disagreeing_controller_never_reuses_previous_trace(self):
        self.begin(self.rocket)
        self.call(self.rocket,2)
        self.call(self.light)
        self.assertIsNone(self.physical())
        self.call(self.light,2)
        self.assertEqual(self.origin.stack,[])
        self.assertEqual(self.origin.total,0)

    def test_no_sampling_api(self):
        self.api.prevent_hooking_direct_calls=None
        self.begin(self.light)
        self.assertEqual(self.physical(),(None,self.vec(62)))
        self.native.assert_not_called()

    def test_scoped_stock_instant_fire(self):
        self.origin.instant=True
        mode=Obj(Class=Obj(Name='FiringModeDefinition'),FireType=0)
        self.args.FiringModeDefinition=mode
        seen=[]
        self.native=lambda md:seen.append(md.FireType)
        self.assertIs(self.call(self.light),self.api.Block)
        self.assertEqual(seen,[3])
        self.assertEqual(mode.FireType,0)
        self.call(self.light,2)
        self.assertEqual(self.origin.converted,1)
        for value in (1,2,3,4):
            mode.FireType=value
            self.assertIsNone(self.call(self.light))
            self.call(self.light,2)
            self.assertEqual(mode.FireType,value)
        mode.FireType=0
        self.assertIsNone(self.call(self.rocket))
        self.call(self.rocket,2)
        self.assertEqual(seen,[3])

    def test_restore_even_if_original_raises_and_no_second_shot(self):
        self.origin.instant=True
        mode=Obj(Class=Obj(Name='FiringModeDefinition'),FireType=0)
        self.args.FiringModeDefinition=mode
        self.native=Mock(side_effect=RuntimeError('test'))
        self.assertIs(self.call(self.light),self.api.Block)
        self.call(self.light,2)
        self.assertEqual(mode.FireType,0)
        self.assertFalse(self.origin.instant)
        self.assertIsNone(self.call(self.light))
        self.native.assert_called_once()

    def test_non_remote_and_default_do_not_change_bullets(self):
        mode=Obj(Class=Obj(Name='FiringModeDefinition'),FireType=0)
        self.args.FiringModeDefinition=mode
        self.assertIsNone(self.call(self.light))
        self.call(self.light,2)
        self.origin.instant=True
        self.world.NetMode=2
        self.assertIsNone(self.call(self.light))
        self.native.assert_not_called()

    def test_shutdown_on_recursion(self):
        for _ in range(15):self.begin(self.light)
        self.assertFalse(self.origin.ready)
        self.assertIsNone(self.physical())
