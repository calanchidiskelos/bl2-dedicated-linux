"""Verify the bounded four-slot observer using synthetic game objects only."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import community_status as status, compose, private_profile
from experiments.windows.export_server import export_server
from test_lab_windows import INI, synthetic


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "community_status.json"
        self.engine = Record(GamePlayers=[])
        self.hooks = Record(Type=Record(PRE=0, POST=1), has_hook=Mock(return_value=True), add_hook=Mock())
        self.sdk = Record(hooks=self.hooks, find_all=lambda cls: [], find_object=lambda *args: self.engine)
        self.guards = Record(installed=[(i,) for i in range(6)], failed=False)
        self.settings = Record(Class=Record(Name="WillowOnlineGameSettings"), bIsLanMatch=True,
                               bIsDedicated=True, bShouldAdvertise=True, bAllowJoinInProgress=True,
                               NumPublicConnections=4, NumPrivateConnections=0, NumOpenPublicConnections=4)
        self.api = Record(LanAnnouncePort=14001, LanBeaconState=1,
                          GetGameSettings=Mock(return_value=self.settings))
        cls = Record(ClassDefaultObject=Record(SessionName="Game"))
        self.game = Record(Class=Record(Name="WillowCoopGameInfo"), GameInterface=self.api,
                           NumPlayers=0, MaxPlayers=4, PlayerReplicationInfoClass=cls)
        self.world = Record(NetMode=1, GRI=Record(PRIArray=[]), Game=self.game,
                            _path_name=lambda: "Caverns_P.TheWorld")
        self.obj = Record(WorldInfo=self.world)
        self.probe = status.CommunityStatus(self.sdk, self.guards, self.path)

    def sample(self, now=100):
        with patch.object(status._cs_time, "monotonic", return_value=now):
            self.probe.poll(self.obj)
        return status.read_status(self.path, pid=os.getpid(), now=now)

    def test_fill_leave_and_refill_without_recording_users_or_writing_slots(self):
        for i, count in enumerate([0, 1, 2, 3, 4, 3, 4, 2, 1, 0]):
            self.game.NumPlayers = count
            self.world.GRI.PRIArray = [Record(Name="PRIVATE_PLAYER")] * count
            self.settings.NumOpenPublicConnections = 4 - count
            row = self.sample(100 + i * 3)
            self.assertTrue(row["ready"])
            self.assertEqual(row["state"], "full" if count == 4 else "open")
            self.assertEqual(row["players"], count)
            self.assertEqual(row["identities"], count)
            self.assertEqual(row["open_slots"], 4 - count)
            self.assertEqual(row["available"], 4 - count)
            self.assertNotIn("PRIVATE_PLAYER", self.path.read_text())
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_unsettled_counters_and_lost_hooks_are_not_ready(self):
        self.game.NumPlayers = 2
        self.settings.NumOpenPublicConnections = 2
        self.assertEqual(self.sample()["state"], "transition")
        self.world.GRI.PRIArray = [object(), object()]
        self.settings.NumOpenPublicConnections = 3
        self.assertEqual(self.sample(103)["state"], "transition")
        self.assertEqual(self.settings.NumOpenPublicConnections, 3)
        self.hooks.has_hook.return_value = False
        self.assertFalse(self.sample(106)["guards"])
        self.assertEqual(self.sample(109)["state"], "unavailable")

    def test_absence_changes_and_timeouts(self):
        self.guards.installed.clear()
        self.assertIsNone(self.sample())
        self.guards.installed.extend((i,) for i in range(6))
        self.assertTrue(self.sample()["ready"])
        self.assertEqual(self.sample(101)["wall"], 100)
        self.api.GetGameSettings.side_effect = RuntimeError("PRIVATE")
        row = self.sample(103)
        self.assertFalse(row["lan"])
        self.assertFalse(row["ready"])
        self.assertIsNone(row["open_slots"])
        self.assertNotIn("PRIVATE", self.path.read_text())
        self.world._path_name = lambda: "MenuMap.TheWorld"
        self.assertIsNone(self.sample(119))
        self.assertEqual(self.api.GetGameSettings.call_count, 2)

    def test_stale_malformed_or_wrong_process_is_ignored(self):
        self.assertIsNone(status.read_status(self.path))
        row = self.sample()
        self.assertIsNone(status.read_status(self.path, pid=os.getpid() + 1, now=100))
        for stamp in (99, 116, float("nan")):
            self.assertIsNone(status.read_status(self.path, now=stamp))
        for changes in (dict(ready=1), dict(extra=1), dict(players=True), dict(players=5),
                        dict(wall=float("nan")), dict(state="full"), dict(capacity=1)):
            self.path.write_text(json.dumps({**row, **changes}))
            self.assertIsNone(status.read_status(self.path, now=100))
        for text in ("{", " " * 1025, '{"pid":1,' + json.dumps(row)[1:]):
            self.path.write_text(text)
            self.assertIsNone(status.read_status(self.path, now=100))

    def test_replace_failure_preserves_previous_snapshot(self):
        original = self.sample()
        with patch.object(status._cs_os, "replace", side_effect=PermissionError()):
            self.assertEqual(self.sample(103), original)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_actual_sensor_beats_past_cap_and_private_preflight_never_writes(self):
        server = self.root / "server"
        export_server(server)
        seed, stations = compose.project(synthetic())
        assembled = compose.observer(server, seed, stations, "caverns4")
        for name in ("empty", "caverns"):
            self.assertNotIn(b"COMMUNITY_STATUS", compose.observer(server, seed, stations, name))
        files = {private_profile.MAIN: assembled,
                 private_profile.lab.CONFIG: compose.engine_ini(INI, "caverns4")}
        plan = dict(profile="caverns4", args=compose.arguments("caverns4"), app=49520,
                    build=9218157, level=50, mode=2, missions=287, stations=73, environment={})
        private = private_profile.prepare(files, plan, preflight=True)[0][private_profile.MAIN]
        for code, enabled in ((private, False), (assembled, True)):
            context = {"__name__": "__main__", "__file__": str(self.root / "__main__.py")}
            with patch.dict(sys.modules, unrealsdk=self.sdk), patch.dict(os.environ, {}, clear=True):
                exec(code, context)
                self.assertEqual(context["COMMUNITY_STATUS"] is not None, enabled)
                context["FIXED_TRAVEL"].installed = self.guards.installed
                context["count"] = context["MAX_ROWS"]
                context["callback_for"]("Engine.GameInfo:Timer")(self.obj, None, None, None)
            self.assertEqual(self.path.exists(), enabled)
        self.assertTrue(status.read_status(self.path)["ready"])
