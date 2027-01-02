"""Synthetic one-slot world and fresh character transfers. No BL2 or network."""
import os
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

import guest_travel as gt
import test_guest_travel as fixtures


class ResumeTests(unittest.TestCase):
    def setUp(self):
        switch=patch.dict(os.environ,BL2_LAB_RESUME='1')
        switch.start()
        self.addCleanup(switch.stop)
        f=self.f=fixtures.DustRecoveryTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.t=f.t
        self.w=f.w
        self.assertTrue(f.t.lab_resume)
        station=patch.object(gt,'gt_station',return_value=object())
        station.start()
        self.addCleanup(station.stop)

    def reopen(self,leg):
        f,t,w=self.f,self.t,self.w
        t.started_legs=t.leg=leg
        t.return_ready=leg==2
        t.phase='reopening'
        t.recovery=None
        t.first=None
        t.restored=f.now-5
        t.since=f.now-17
        w.GRI.PRIArray=[]
        w.Game.NumPlayers=0
        w.Game.StartGameState=w.GRI.StartGameState=2
        w._path_name=lambda:gt.GT_MAPS[leg]+'.TheWorld'
        for layer,key in zip(w.StreamingLevels,('audio','combat','light','fx','dynamic',
                                                'side' if leg==1 else 'skybox','px')):
            layer.PackageName=gt.GT_MAPS[leg][:-1]+key
        f.poll()
        self.assertEqual(t.recovery,'automatic_wait')

    def equip(self):
        f,w=self.f,self.w
        w.Game.StartGameState=w.GRI.StartGameState=4
        w.GRI.ActiveDuels=w.GRI.PotentialDuels=[]
        f.pri.InjuredState=f.pri.InjuredDeadState=False
        f.pri.bSaveGameLoaded=True
        pc=f.pc
        pc.Class=Obj(Name='WillowPlayerController')
        pc.bDeleteMe=pc.bTeleporterRestricted=pc.bUsingVehicleSpawnStation=False
        pc.TradeManager=None
        pc.GetCurrentPlaythrough=lambda:2
        pc.GetExpLevelLoadedFromSavedGame=lambda:50
        pc.Pawn=Obj(Weapon=object(),WorldInfo=w,Controller=pc,Class=Obj(Name='WillowPlayerPawn'),
                    bDeleteMe=False,InvManager=Obj(InventoryChain=object()),InjuredState=False,
                    GetExpLevel=lambda:50,GetMaxShieldStrength=lambda:50,GetHealth=lambda:1)

    def transfer(self):
        for method in gt.GT_TRANSFER:
            self.f.watch.guest_counts[method]+=1

    def markers(self):
        return [r for r in self.f.rows if r['event']=='manual_ready']

    def test_both_legs_with_late_logout_and_new_gear(self):
        f,t,w=self.f,self.t,self.w
        f.watch.admission=1
        for leg in (1,2):
            self.reopen(leg)
            f.login()
            self.equip()
            f.poll(1,'begin/Engine.GameInfo:RestartPlayer')
            if leg==2:
                # This time the player was equipped, but had not survived
                # the stability period. None of the confirmations may carry.
                self.transfer()
                f.poll()
                f.poll(5)
                self.assertEqual(t.phase,'done')
                self.assertFalse(t.stable)
            f.logout()
            self.assertIsNone(t.first)
            f.poll(1)
            self.assertEqual(len(self.markers()),leg-1)
            f.poll(3)
            row=self.markers()[-1]
            self.assertEqual((row['leg'],row['world'],row['admission']),
                             (leg,gt.GT_MAPS[leg].lower(),leg*2+1))
            self.assertTrue(row['verified'] and row['lan'])
            self.assertEqual((row['local'],row['players'],row['game_state'],row['gri_state']),(0,0,4,4))
            f.login()
            self.equip()
            f.poll(1)
            self.assertIsNone(t.first)
            self.transfer()
            f.pc.Pawn.Weapon=None
            f.poll(1)
            self.assertIsNone(t.first)
            f.pc.Pawn.Weapon=object()
            f.poll(1)
            self.assertIsNotNone(t.first)
            f.poll(5)
            self.assertEqual(t.phase,'done')
            f.poll(77)
            self.assertIsNone(t.recovery)
            if leg==1:self.assertEqual((t.phase,t.leg),('armed',2))
        self.assertTrue(t.stable)
        self.assertEqual(len(self.markers()),2)
        w.Game.SetStartGameTimer.assert_not_called()
        w.Game.UpdateStartGameState.assert_not_called()
        w.ServerTravel.assert_not_called()
        w.ForceGarbageCollection.assert_not_called()

    def test_no_retry_after_automatic_stability(self):
        f=self.f
        f.login()
        self.equip()
        self.transfer()
        f.poll()
        f.poll(5)
        f.poll(77)
        self.assertTrue(self.t.stable)
        f.logout()
        f.poll(3)
        f.poll(3)
        self.assertEqual(self.markers(),[])

    def test_missing_logout_does_not_open_slot(self):
        f=self.f
        f.login()
        self.w.Game.NumPlayers=0
        self.w.GRI.PRIArray=[]
        f.poll(4)
        f.poll(4)
        self.assertEqual(self.markers(),[])

    def test_no_second_attempt_or_late_data(self):
        f=self.f
        f.ready()
        f.login()
        f.logout()
        self.assertEqual(self.t.phase,'failed')
        self.assertEqual(len(self.markers()),1)

    def test_late_save_during_cleanup_fails(self):
        f=self.f
        f.login()
        f.logout()
        f.poll(1)
        self.transfer()
        f.poll(3)
        self.assertEqual(self.t.phase,'failed')
        self.assertEqual(self.markers(),[])

    def test_wait_for_lan_campaign_and_controller_cleanup(self):
        f=self.f
        f.login()
        f.logout()
        for obj,key,value in ((f.settings,'bAllowJoinInProgress',False),
                              (self.w.GRI.MissionTracker,'bDataValidated',False),
                              (self.t.sdk,'find_all',Mock(return_value=[Obj(Name='stale_pawn')]))):
            f.poll(1)
            with patch.object(obj,key,value):
                f.poll(4)
            self.assertEqual(self.markers(),[])
        f.poll(3)
        f.poll(3)
        self.assertEqual(len(self.markers()),1)

    def test_fresh_300_second_budget(self):
        f=self.f
        f.ready()
        f.poll(299)
        self.assertEqual(self.t.phase,'rejoining')
        f.poll(2)
        self.assertEqual(self.t.phase,'failed')

    def test_early_return_checks_both_clocks_and_revalidates(self):
        f,t,w=self.f,self.t,self.w
        t.selection_recovery=t.delay_reopen=t.early_return=True
        w.Game.CharacterSelectQuickStartTimeInSeconds=5
        w.Game.StartGameTimer=110
        f.login()
        with patch.object(gt,'gp_timer',return_value=True) as ready:
            f.poll()
            f.now+=2
            f.poll(.5)
            w.Game.SetStartGameTimer.assert_not_called()
            ready.return_value=False
            f.poll(1)
            ready.return_value=True
            f.poll()
            f.poll(.75)
            w.Game.SetStartGameTimer.assert_not_called()
            f.poll(.25)
            f.poll(5)
            w.Game.SetStartGameTimer.assert_called_once_with(5)
            self.assertEqual([r['minimum'] for r in f.rows if r['event']=='quick_start'],[1])

    def test_early_return_keeps_outbound_and_manual_delay(self):
        f,t,w=self.f,self.t,self.w
        t.selection_recovery=t.delay_reopen=t.early_return=True
        w.Game.CharacterSelectQuickStartTimeInSeconds=5
        w.Game.StartGameTimer=110
        f.login()
        with patch.object(gt,'gp_timer',return_value=True):
            for leg,stage,manual in [(1,'automatic',False),(2,'manual',True),(2,'automatic',True)]:
                t.leg,t.recovery,t.recovery_used=leg,stage,manual
                t.eligible_since=None
                t.shortened=False
                w.Game.SetStartGameTimer.reset_mock()
                def select(delta):
                    w.TimeSeconds+=delta
                    f.now+=delta
                    t.selection(w,gt.GT_MAPS[leg].lower(),f.pri,{})
                select(0)
                select(9)
                w.Game.SetStartGameTimer.assert_not_called()
                select(1)
                w.Game.SetStartGameTimer.assert_called_once_with(5)
                self.assertNotIn('minimum',f.rows[-1])

    def test_shortcut_only_for_automatic_admission_after_ten_seconds(self):
        f,t,w=self.f,self.t,self.w
        w.Game.CharacterSelectQuickStartTimeInSeconds=5
        w.Game.StartGameTimer=110
        f.login()
        with patch.object(gt,'gp_timer',return_value=True):
            f.poll()
            f.poll(9)
            w.Game.SetStartGameTimer.assert_not_called()
            f.poll(1)
            f.poll(3)
            w.Game.SetStartGameTimer.assert_called_once_with(5)
            self.assertEqual([r['event'] for r in f.rows if r['event'] in
                              ('selection_ready','native_countdown','quick_start')],
                             ['selection_ready','quick_start'])
            f.logout()
            f.poll(1)
            f.poll(3)
            f.login()
            f.poll()
            f.poll(11)
            w.Game.SetStartGameTimer.assert_called_once_with(5)

    def test_original_profile_keeps_countdown(self):
        f=self.f
        with patch.dict(os.environ,BL2_LAB_RESUME='0'),patch.object(gt,'gp_timer',return_value=True):
            f.prepare()
            f.login()
            f.poll()
            f.poll(12)
            f.w.Game.SetStartGameTimer.assert_not_called()
            self.assertIn('native_countdown',[r['event'] for r in f.rows])

    def test_unset_preserves_original_dust_only_policy(self):
        with patch.dict(os.environ,BL2_LAB_RESUME='0'):
            f=self.f
            f.prepare()
            f.login()
            f.pri.bSaveGameLoaded=True
            f.logout()
            self.assertEqual(f.t.phase,'failed')
            self.assertEqual(self.markers(),[])
