"""Synthetic menu and hook tests. No running SDK, network, game or real account."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import lobby_probe as lobby


PRIVATE = "PRIVATE_VALUE"


def _native(path):
    method = Mock(side_effect=AssertionError("Passive observers cannot invoke this method"))
    method._func = Record(_path_name=lambda: path)
    return method


class LobbyProbeTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.path = Path(private.name) / "trace.jsonl"
        self.clock = self.enterContext(patch.object(lobby.time, "monotonic", return_value=100.0))
        self.hooks = Record(Type=Record(PRE=0, POST=1), add_hook=Mock(), has_hook=Mock(return_value=True))
        self.settings = Record(GameState=Record(name="OGS_NoSession"), bIsDedicated=False,
                               bShouldAdvertise=False, bIsLanMatch=False, bAllowInvites=True,
                               NumPublicConnections=0, NumPrivateConnections=1,
                               OwningPlayerName=PRIVATE, OwningPlayerId=PRIVATE)
        self.api = Record(GetGameSettings=Mock(return_value=self.settings), CurrentGameState=0,
                          CurrentMatchmakingType=Record(name="SMT_Invalid"), ServerSessionName="Game",
                          CreateOnlineGameCompleteDelegates=[], StartOnlineGameCompleteDelegates=[object()],
                          CreateOnlineGame=_native("Engine.OnlineGameInterface:CreateOnlineGame"),
                          OnCreateOnlineGameComplete=_native("Engine.OnlineGameInterface:OnCreateOnlineGameComplete"),
                          StartOnlineGame=_native("Engine.OnlineGameInterface:StartOnlineGame"))
        self.sub = Record(GameInterface=self.api,
                          Sessions=[Record(GameSettings=self.settings, SessionName="Game")],
                          PlayerInterface=Record(GetLoginStatus=Mock(return_value=Record(name="LS_LoggedIn"))))
        self.game = Record(OnlineSub=self.sub, GameInterface=self.api, NumPlayers=0, StartGameState=0,
                           PlayerReplicationInfoClass=Record(ClassDefaultObject=Record(SessionName="Game")))
        self.world = Record(Game=self.game, NetMode=0, _path_name=lambda: "MenuMap.TheWorld")
        self.pc = Record(WorldInfo=self.world, OnlineSub=self.sub, PlayerName=PRIVATE)
        self.spark = Record(SparkInitialization=None, IsSparkEnabled=lambda: False, IsShiftEnabled=lambda: True,
                            StartSparkInitialization=_native("WillowGame.SparkInterface:StartSparkInitialization"))
        self.engine = Record(GamePlayers=[Record(Actor=self.pc)], SparkInterface=self.spark, OnlineSubsystem=self.sub)
        self.movie = Record(SetNetworkMode=_native("WillowGame.LobbyGFxMovie:SetNetworkMode"))
        self.sdk = Record(hooks=self.hooks, find_object=Mock(return_value=self.engine),
                          find_class=Mock(return_value=Record(ClassDefaultObject=self.movie)))
        self.probe = lobby.LobbyProbe(self.sdk, self.path)

    def tearDown(self):
        for fn in (self.api.CreateOnlineGame, self.api.StartOnlineGame, self.api.OnCreateOnlineGameComplete,
                   self.spark.StartSparkInitialization, self.movie.SetNetworkMode):
            fn.assert_not_called()
        self.assertNotIn(PRIVATE, self.path.read_text(encoding="ascii"))

    def rows(self, event):
        records = [json.loads(line) for line in self.path.read_text(encoding="ascii").splitlines()]
        return [r for r in records if r["event"] == event]

    def tick(self, elapsed=0):
        self.clock.return_value = 100.0 + elapsed
        self.assertIsNone(self.probe.poll(self.pc, None, None, None))

    def test_passive_step_comparison_and_early_hook(self):
        self.probe.install_steps()
        self.assertEqual(self.rows("api")[0]["methods"], list(lobby.STEP_HOOKS))
        target, kind, _, observe = self.hooks.add_hook.call_args_list[0].args
        self.assertEqual(target, "GearboxFramework.SparkInitializationProcess:StartProcess")
        self.assertEqual(kind, self.hooks.Type.POST)
        for result in (False, False, True):
            self.assertIsNone(observe(self.spark, Record(secret=PRIVATE), result, None))
        self.assertEqual([v["code"] for v in self.rows("call")], [0, 1])
        self.spark.SparkInitialization = Record()
        values = dict(GetLoginStatus="LS_LoggedIn", IsInitializing=True, CurrentStep=0,
                      IsTmsComplete=False, receivers=[PRIVATE], Waiting=PRIVATE)
        with patch.object(lobby, "sp_health", return_value={"values": values}, create=True):
            self.tick()
        info = self.rows("sample")[0]["spark"]
        self.assertEqual(info["CurrentStep"], 0)
        self.assertTrue(info["spark_login"])
        self.assertFalse(info["IsTmsComplete"])
        self.assertNotIn("Waiting", info)

    def test_local_menu_does_not_imply_started_online_game(self):
        self.tick()
        self.sdk.find_object.assert_called_with("WillowGame.WillowGameEngine", "Transient.WillowGameEngine_0")
        self.api.GetGameSettings.assert_called_once_with("Game")
        row, = self.rows("sample")
        self.assertEqual((row["map"], row["net"], row["local"]), ("MenuMap", 0, 1))
        self.assertEqual((row["status"], row["state"], row["cached"], row["match"]),
                         ("active", 0, 0, "SMT_Invalid"))
        self.assertEqual((row["sessions"], row["create_listeners"], row["start_listeners"]), (1, 0, 1))
        self.assertTrue(row["signed_in"] and row["server_key"] and row["named"] and row["linked"])
        self.assertIs(row["flags"]["bShouldAdvertise"], False)
        self.assertEqual(row["flags"]["NumPrivateConnections"], 1)
        self.assertTrue(row["spark"]["IsShiftEnabled"])
        self.assertFalse(row["spark"]["IsSparkEnabled"])

    def test_unavailable_absent_and_active_have_distinct_evidence(self):
        self.api.GetGameSettings.side_effect = [RuntimeError(PRIVATE), None, self.settings]
        self.tick()
        self.tick(1)
        self.api.CurrentGameState = Record(name="OGS_InProgress")
        self.settings.GameState = 1
        self.tick(2)
        first, second, third = self.rows("sample")
        self.assertEqual([r["status"] for r in (first, second, third)], ["unavailable", "absent", "active"])
        self.assertIsNone(first["state"])
        self.assertIsNone(second["cached"])
        self.assertEqual((third["state"], third["cached"]), (3, 1))

    def test_no_private_labels_or_invalid_settings_are_exported(self):
        self.game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName = PRIVATE
        self.game.NumPlayers = PRIVATE
        self.api.ServerSessionName = self.sub.Sessions[0].SessionName = PRIVATE
        self.api.CurrentMatchmakingType.name = PRIVATE
        self.world._path_name = lambda: PRIVATE + ".TheWorld"
        self.settings.bIsDedicated = 1
        self.settings.bAllowInvites = PRIVATE
        self.settings.NumPublicConnections = True
        self.settings.NumPrivateConnections = 256
        self.settings.NumOpenPrivateConnections = -1
        self.spark.IsShiftEnabled = lambda: PRIVATE
        self.sub.PlayerInterface.GetLoginStatus.side_effect = ValueError(PRIVATE)
        self.tick()
        row, = self.rows("sample")
        self.api.GetGameSettings.assert_called_once_with("Game")
        self.assertEqual(row["map"], "other")
        self.assertIsNone(row["players"])
        self.assertIsNone(row["match"])
        self.assertIsNone(row["signed_in"])
        self.assertEqual(row["flags"], {"bShouldAdvertise": False, "bIsLanMatch": False})
        self.assertNotIn("IsShiftEnabled", row["spark"])
        for invalid in (None, True, 3.0, -1, 6, Record(name=PRIVATE)):
            self.assertIsNone(lobby.state(invalid))
        for index, name in enumerate(lobby.STATES):
            self.assertEqual(lobby.state(Record(name=name)), index)
            self.assertEqual(lobby.state(index), index)

    def test_menu_fallback_and_monotonic_deduplication(self):
        self.game.OnlineSub = self.game.GameInterface = None
        self.tick()
        self.api.CurrentGameState = 1
        self.tick(.1)
        self.tick(1)
        self.tick(2)
        self.tick(6)
        self.assertEqual([r["state"] for r in self.rows("sample")], [0, 1, 1])
        self.assertEqual(self.api.GetGameSettings.call_count, 4)
        self.assertEqual(len(self.rows("init")), 1)
        self.assertFalse(self.rows("fault"))

    def test_hooks_use_approved_paths_once_and_capture_pre_post_without_blocking(self):
        self.sub.CreateOnlineGame = self.api.CreateOnlineGame
        self.sub.UpdateOnlineGame = _native("Unknown.Secret:UpdateOnlineGame")
        self.sub.EndOnlineGame = _native("Engine.OnlineGameInterface:Other")
        self.tick()
        self.tick(1)
        calls = [c.args for c in self.hooks.add_hook.call_args_list]
        self.assertEqual(len(calls), len({(path, kind) for path, kind, _, _ in calls}))
        self.assertFalse(any(path.startswith("Unknown.") or path.endswith(":Other") for path, *_ in calls))
        callbacks = {(path.split(":")[-1], kind): cb for path, kind, _, cb in calls}
        args = Record(SessionName="GameSession", NewGameSettings=self.settings, Private=PRIVATE)
        self.assertIsNone(callbacks["CreateOnlineGame", 0](self.api, args, True, None))
        self.assertIsNone(callbacks["CreateOnlineGame", 1](self.api, args, True, None))
        complete = Record(SessionName=PRIVATE, bWasSuccessful=False, Settings=self.settings)
        self.assertIsNone(callbacks["OnCreateOnlineGameComplete", 1](self.api, complete, True, None))
        pre, post, result = self.rows("call")
        self.assertEqual((pre["phase"], pre["key"], pre["ok"]), ("pre", "GameSession", None))
        self.assertEqual((post["phase"], post["ok"], result["ok"]), ("post", True, False))
        self.assertIsNone(result["key"])
        self.assertEqual(result["flags"], lobby.flags(self.settings))
        self.assertIs(args.NewGameSettings, self.settings)

    def test_only_confirmed_pairs_are_reported_as_installed(self):
        def verify(path, kind, uid):
            if path.endswith(":StartOnlineGame"):
                raise RuntimeError(PRIVATE)
            return not path.endswith(":CreateOnlineGame") or kind == self.hooks.Type.PRE

        self.hooks.has_hook.side_effect = verify
        self.tick()
        row, = [r for r in self.rows("api") if r["role"] == "interface"]
        self.assertEqual(row["methods"], ["OnCreateOnlineGameComplete"])
        self.assertNotIn("Engine.OnlineGameInterface:StartOnlineGame", self.probe.registered)
        self.assertEqual(len(self.rows("sample")), 1)

    def test_missing_settings_and_non_boolean_callbacks_are_not_success(self):
        callback = self.probe.callback("UpdateOnlineGame", "post")
        self.assertIsNone(callback(None, Record(UpdatedGameSettings=self.settings), 1, None))
        self.assertIsNone(callback(None, None, PRIVATE, None))
        first, second = self.rows("call")
        self.assertIsNone(first["ok"])
        self.assertEqual(first["flags"], lobby.flags(self.settings))
        self.assertEqual(second["flags"], {})
        self.assertIsNone(second["ok"])
        with patch.object(self.probe, "log", side_effect=OSError(PRIVATE)):
            self.assertIsNone(callback(None, None, None, None))

    def test_poll_recovers_from_fault_without_recursion_or_disclosure(self):
        self.sdk.find_object.side_effect = [ValueError(PRIVATE), ValueError(PRIVATE), self.engine]
        self.tick()
        self.tick(1)
        self.tick(2)
        self.assertEqual(len(self.rows("fault")), 1)
        self.assertFalse(self.probe.busy)
        self.assertEqual(len(self.rows("sample")), 1)
        self.probe.busy = True
        self.tick(10)
        self.assertEqual(self.sdk.find_object.call_count, 3)

    def test_spark_signature_excludes_actual_arguments_and_defaults(self):
        prop = Record(Name="UserIndex", Class=Record(Name="IntProperty"), PropertyFlags=128 | 16,
                      Value=PRIVATE, Default=PRIVATE)
        result = Record(Name="ReturnValue", Class=Record(Name="BoolProperty"), PropertyFlags=128 | 1024)
        values = lobby.spark_declaration(Record(_properties=lambda: [prop, result, Record(PropertyFlags=0)]))
        self.assertNotIn(PRIVATE, repr(values))
        self.assertEqual(len(values), 2)
        self.assertTrue(values[0]["optional"])
        self.assertTrue(values[1]["result"])
        prop.Name = "Unexpected value!"
        self.assertIsNone(lobby.spark_declaration(Record(_properties=lambda: [prop]))[0]["field"])

    def test_row_limit_stops_poll_and_callback_writes(self):
        self.probe.count = 1399
        self.probe.callback("StartOnlineGame", "pre")(None, None, None, None)
        self.probe.callback("StartOnlineGame", "post")(None, None, True, None)
        self.tick()
        self.assertEqual(self.probe.count, 1400)
        self.assertEqual(len(self.rows("call")), 1)
        self.sdk.find_object.assert_not_called()

    def test_standalone_entry_point_installs_passive_poll_hooks(self):
        context = {"__name__": "__main__", "__file__": str(self.path.with_name("__main__.py"))}
        with patch.dict(sys.modules, unrealsdk=self.sdk):
            exec(Path(lobby.__file__).read_text(encoding="utf-8"), context)
        installed = [call.args for call in self.hooks.add_hook.call_args_list]
        self.assertIn("Engine.PlayerController:PlayerTick", [entry[0] for entry in installed])
        self.assertIn("Engine.GameInfo:Timer", [entry[0] for entry in installed])
        polls = [entry for entry in installed if entry[2] == "bl2_lobby_probe"]
        steps = [entry for entry in installed if entry[2].startswith("bl2_lobby_step_")]
        self.assertEqual(len(polls), 6)
        self.assertEqual(len(installed), len(polls) + len(steps))
        self.assertTrue(all(kind == 1 and cb == context["monitor"].poll for _, kind, _, cb in polls))
        self.assertEqual([path for path, _, _, _ in steps],
                         ["GearboxFramework.SparkInitializationProcess:" + k for k in lobby.STEP_HOOKS])
        self.assertTrue(all(kind == 1 and callable(cb) for _, kind, _, cb in steps))
        self.sdk.find_object.assert_not_called()

    def test_sdk_file_entry_point_is_independent_of_module_name(self):
        context = {"__name__": "sdk_mods", "__file__": str(self.path.with_name("__main__.py"))}
        with patch.dict(sys.modules, unrealsdk=self.sdk):
            path = Path(lobby.__file__)
            exec(path.with_name("spark_path.py").read_text(encoding="utf-8") + "\n"
                 + path.read_text(encoding="utf-8"), context)
        self.assertTrue(callable(context["sp_health"]))
        self.assertIn("monitor", context)
        self.assertTrue(context["monitor"].file.is_absolute())
        self.assertEqual(context["monitor"].file.name, "lobby.jsonl")
        self.assertTrue(self.hooks.add_hook.called)
