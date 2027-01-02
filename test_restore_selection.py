"""Private VPS recovery. Simulated map timers and a fresh guest, no game."""
from types import SimpleNamespace as Obj
from unittest.mock import patch, Mock
import os
import unittest
import test_round50_resume as fixture
import guest_travel as gt

class RestoreTests(unittest.TestCase):
    def setUp(self):
        switch=patch.dict(os.environ,BL2_SELECTION_RECOVERY='1')
        switch.start()
        self.addCleanup(switch.stop)
        self.r=fixture.ResumeTests()
        self.addCleanup(self.r.doCleanups)
        self.r.setUp()
        self.t,self.f,self.w=self.r.t,self.r.f,self.r.w
        self.t.cleanup_available=Mock(return_value=True)
        self.t.seed.snapshot=Mock()
        self.assertTrue(self.t.selection_recovery)
        for obj,key,value in [(gt,'lt_stations',True),(gt,'iw_func',Obj(FunctionFlags=0x20002)),
                              (gt,'iw_route','WillowGame.WillowGameInfo:UpdateStartGameState'),(gt,'iw_params',[])]:
            p=patch.object(obj,key,return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def launch(self):
        self.f.login()
        self.f.logout()
        self.f.poll(1)
        self.f.poll(3)
        self.assertTrue(self.t.reloading)
        self.w.ServerTravel.assert_called_once_with('Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)
        self.f.poll(1)
        self.assertFalse(self.t.fresh)
        self.assertEqual(self.r.markers(),[])

    def reset(self):
        w=self.w
        w.TimeSeconds=0
        w.Game.bUseSeamlessTravel=True
        w.Game.StartGameState=w.GRI.StartGameState=0
        def step():
            w.Game.StartGameState+=1
            w.GRI.StartGameState+=1
        w.Game.UpdateStartGameState.side_effect=step
        self.f.poll(2)
        self.assertTrue(self.t.fresh)
        self.assertEqual(w.Game.UpdateStartGameState.call_count,2)
        w.ForceGarbageCollection.assert_called_once_with(True)
        self.f.poll(5)
        self.assertEqual(self.r.markers(),[])

    def test_reset_recovery_requires_fresh_character_publication(self):
        self.launch()
        self.reset()
        self.f.poll(3)
        marker,=self.r.markers()
        self.assertEqual((marker['admission'],marker['game_state'],marker['gri_state']),(4,2,2))
        self.assertIs(marker['selection_verified'],True)
        self.assertEqual(self.t.recovery,'manual_wait')
        self.assertEqual([x['event'] for x in self.f.rows if x['event'] in
                         ('selection_reload','selection_fresh','selection_restored','manual_ready',
                         'departure','cleanup_requested')],['selection_reload','selection_fresh','selection_restored','manual_ready'])
        self.f.login()
        self.w.Game.CharacterSelectQuickStartTimeInSeconds=5
        with patch.object(gt,'gp_timer',return_value=True):
            self.f.poll(1)
            self.f.poll(11)
        self.w.Game.SetStartGameTimer.assert_called_once_with(5)
        self.r.equip()
        self.f.poll(1)
        self.assertIsNone(self.t.first)
        self.r.transfer()
        self.f.poll(1)
        self.f.poll(5)
        self.f.poll(78)
        self.assertTrue(self.t.stable)
        self.assertEqual(self.t.started_legs,2)
        self.w.ServerTravel.assert_called_once()

    def test_time_alone_cannot_open_an_existing_match(self):
        self.launch()
        self.f.poll(45)
        self.assertEqual(self.t.phase,'failed')
        self.assertFalse(self.r.markers())

    def test_lower_time_with_finished_match_fails(self):
        self.launch()
        self.w.TimeSeconds=0
        self.w.Game.bUseSeamlessTravel=True
        self.f.poll(1)
        self.assertEqual(self.t.phase,'failed')
        self.w.Game.UpdateStartGameState.assert_not_called()

    def test_disconnect_cleanup_blocks_admission(self):
        self.launch()
        self.f.poll(1,'begin/Engine.GameInfo:PreLogin')
        self.assertEqual(self.t.phase,'failed')
        self.assertFalse(self.r.markers())

    def test_changed_campaign_between_checks(self):
        self.launch()
        self.reset()
        self.t.verify.return_value=False
        self.f.poll(3)
        self.assertFalse(self.r.markers())
        self.assertEqual(self.t.phase,'failed')

    def test_late_save_excludes_reentry(self):
        self.launch()
        self.r.transfer()
        self.f.poll()
        self.assertEqual(self.t.phase,'failed')
        self.assertFalse(self.r.markers())

    def test_changed_state_on_second_readback(self):
        self.launch()
        self.reset()
        self.w.GRI.StartGameState=4
        self.f.poll(3)
        self.assertFalse(self.r.markers())
        self.assertEqual(self.t.phase,'failed')

    def test_no_second_reload(self):
        self.launch()
        self.reset()
        self.f.poll(3)
        self.f.login()
        self.f.logout()
        self.assertEqual(self.t.phase,'failed')
        self.w.ServerTravel.assert_called_once()
