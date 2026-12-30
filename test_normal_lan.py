"""Synthetic, offline checks for the ordinary host's passive LAN observer."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from normal_lan import NormalLan, normal_ready


class NormalLanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'lan.jsonl'
        self.watch = NormalLan(None, self.path)
        self.settings = Record(bIsLanMatch=True, bIsDedicated=False, bShouldAdvertise=True,
                               bAllowJoinInProgress=True, NumPublicConnections=4,
                               NumPrivateConnections=0, NumOpenPublicConnections=3,
                               session='private-name')
        self.interface = Record(LanAnnouncePort=14001, LanBeaconState=1,
                                GetGameSettings=lambda key: self.settings if key == 'Game' else None,
                                CreateOnlineGame=Mock(side_effect=AssertionError))
        game = Record(Class=Record(Name='WillowCoopGameInfo'), MaxPlayers=4, NumPlayers=1,
                      OnlineSub=Record(GameInterface=self.interface))
        self.pri = Record(ExpLevel=50, bSaveGameLoaded=True, PlayerName='private-name')
        self.tracker = Record(MissionList=[Record(Status=n) for n in [0]*10 + [1]*2 + [4]*14],
                              GetActiveMission=lambda: 'private-mission')
        gri = Record(PRIArray=[self.pri], GetCurrPlaythrough=lambda: 2, MissionTracker=self.tracker)
        self.world = Record(GRI=gri, Game=game, NetMode=2, PreparingLevelNames=[],
                            StreamingLevels=[1, 2], _path_name=lambda: 'Loader.TheWorld',
                            CommittedPersistentLevel=Record(_path_name=lambda: 'Interlude_P.PersistentLevel'))
        self.pc = Record(Class=Record(Name='WillowPlayerController'), bDeleteMe=False,
                         PlayerReplicationInfo=self.pri, WorldInfo=self.world,
                         GetExpLevelLoadedFromSavedGame=lambda: 50)
        self.pri.Owner = self.pc
        self.pc.Pawn = Record(Controller=self.pc, WorldInfo=self.world,
                              bDeleteMe=False, GetExpLevel=lambda: 50)
        self.engine = Record(GamePlayers=[Record(Actor=self.pc)])
        self.clock = patch('normal_lan.time.time', return_value=1000)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def sample(self, t):
        self.world.TimeSeconds = t
        with patch('normal_lan.time.time', return_value=980+t), patch('normal_lan.time.monotonic',return_value=t):
            self.watch.observe(self.world, self.engine)
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_only_confirmed_host_can_start(self):
        self.assertFalse(normal_ready(self.sample(17), 10, 3))
        self.assertEqual(len(self.sample(18)), 1)
        rows = self.sample(20)
        self.assertTrue(normal_ready(rows, 10, 3))
        self.assertEqual(rows[1]['map'], 'interlude_p')
        self.assertEqual((rows[0]['mission_count'], rows[0]['mission_active'], rows[0]['mission_completed']),
                         (16, 2, 14))
        self.assertIsNone(rows[1]['mission_count'])
        self.assertNotIn('private', self.path.read_text())
        self.interface.CreateOnlineGame.assert_not_called()
        self.assertLess(self.path.stat().st_size/len(rows)*500, 524288)

    def test_direct_and_loader_maps_do_not_mix(self):
        self.sample(14)
        self.world._path_name = lambda: 'Glacial_P.TheWorld'
        self.world.CommittedPersistentLevel = None
        self.assertFalse(normal_ready(self.sample(17), 60, 60))
        self.assertTrue(normal_ready(self.sample(20), 60, 60))
        self.world._path_name = lambda: 'MenuMap.TheWorld'
        self.assertFalse(normal_ready(self.sample(22), 60, 60))

    def test_requires_matching_live_network_and_a_loaded_map(self):
        self.sample(17)
        rows = self.sample(20)
        for udp, beacon in ((9, 3), (10, 2), (float('nan'), 5), (10, None)):
            self.assertFalse(normal_ready(rows, udp, beacon))
        for k, v in dict(observed_at=1005, net=1, players=2, limit=1, identities=2,
                         local=0, streaming=0, loading=1, t=17, game='Menu', mode=1,
                         host_loaded=False, host_level=1, host_pri_level=51, host_verified=False,
                         status='absent', lan_port=7777, lan_state=0).items():
            with self.subTest(field=k):
                bad = dict(rows[-1], **{k: v})
                self.assertFalse(normal_ready([*rows,bad], 10, 3))
                self.assertFalse(normal_ready([rows[0],bad], 10, 3))
        for k, v in dict(bIsDedicated=1, bShouldAdvertise=0, bIsLanMatch=0, bAllowJoinInProgress=0,
                         NumOpenPublicConnections=0, NumPrivateConnections=None).items():
            bad = [dict(x,flags=dict(x['flags'], **{k:v})) for x in rows]
            self.assertFalse(normal_ready(bad, 10, 3))
        with patch('normal_lan.time.time', return_value=1013):
            self.assertFalse(normal_ready(rows, 10, 3))

    def test_no_host_confusion_or_fallback_to_old_rows(self):
        self.sample(14)
        self.assertTrue(normal_ready(self.sample(17), 10, 3))
        self.world.Game.NumPlayers = 2
        self.world.GRI.PRIArray.insert(0, Record(ExpLevel=51, PlayerName='private-guest'))
        joined = self.sample(20)
        self.assertFalse(normal_ready(joined, 10, 3))
        self.assertEqual(joined[-1]['host_level'], 50)
        self.pri.Owner = None
        self.assertFalse(self.sample(22)[-1]['host_verified'])
        self.assertNotIn('private', self.path.read_text())

    def test_unknown_state_is_not_a_zero(self):
        self.tracker.MissionList = [Record()]
        self.world.Game.OnlineSub.GameInterface = None
        self.world._path_name = lambda: 'private-unknown'
        self.assertEqual(self.sample(3)[-1]['world'], 'other')
        self.world._path_name = lambda: 'Loader.TheWorld'
        row = self.sample(18)[-1]
        self.assertEqual(row['status'], 'absent')
        self.assertIsNone(row['mission_count'])
        self.assertFalse(normal_ready(self.sample(20), 10, 3))
        self.assertNotIn('private', self.path.read_text())
