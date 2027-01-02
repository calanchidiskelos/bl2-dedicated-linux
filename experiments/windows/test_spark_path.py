"""Synthetic Spark declarations and VM guards. Never launch Steam or the game."""
import json
import os
from pathlib import Path
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import private_session, run_private as runner, spark_path as sp


SECRET = "PRIVATE_VALUE"


def declaration(path, fields=()):
    return Record(Name=path.rpartition(":")[2], _path_name=lambda: path,
                  _properties=lambda: fields, DefaultValue=SECRET)


def prop(name, kind, flags=128, **extra):
    return Record(Name=name, Class=Record(Name=kind), PropertyFlags=flags,
                  DefaultValue=SECRET, **extra)


class LocalUserTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.world = Record(NetMode=1, _path_name=lambda: "Caverns_P.TheWorld", bStartup=False,
                            bBegunPlay=True, PreparingLevelNames=[], GRI=Record(PRIArray=[]),
                            Game=Record(NumPlayers=0, MaxPlayers=4, OnlineSub=Record(Sessions=[])))
        self.fn = declaration(sp.LocalUserTrial.viewport_type + ":CreatePlayer",
                              [prop("ControllerId", "IntProperty"), prop("OutError", "StrProperty", 384),
                               prop("bSpawnActor", "BoolProperty"), prop("ReturnValue", "ObjectProperty", 1408)])
        self.cls = Record(ClassDefaultObject=Record(Name="Default__View", CreatePlayer=Mock(func=self.fn)))
        self.engine = Record(GamePlayers=[], GameViewport=None, LocalPlayerClass=object(),
                             GameViewportClientClass=self.cls)
        self.view = Record(Name=SECRET, Class=self.cls, Outer=self.engine, CreatePlayer=Mock(func=self.fn), ObjectFlags=0)
        self.user = Record(Name=SECRET, Class=Record(ClassDefaultObject=None), Actor=None, Outer=self.engine,
                           ControllerId=0, ViewportClient=self.view, ObjectFlags=4)
        self.existing = []
        def create(slot, error, spawn):
            self.existing.append(self.user)
            self.engine.GamePlayers.append(self.user)
            return self.user, ""
        self.view.CreatePlayer.side_effect = create
        def instances(kind, exact):
            if kind == "Engine.LocalPlayer":
                return self.existing
            return [self.view] if kind == "Engine.GameViewportClient" and self.sdk.construct_object.called else []
        self.sdk = Record(find_all=instances, find_class=Mock(return_value=self.cls),
                          construct_object=Mock(return_value=self.view))
        self.trial = sp.LocalUserTrial(self.sdk, lambda **kw: self.rows.append(kw))

    def test_trace_first_update_before_login_and_cleanup(self):
        bound = {}
        def add(route, kind, key, callback):
            bound[route, kind, key] = callback
        hooks = Record(Type=Record(PRE=0, POST=1), add_hook=add, has_hook=lambda *key: key in bound,
                       remove_hook=lambda *key: bound.pop(key))
        self.sdk.hooks = hooks
        self.trial.start(self.world, self.engine)
        signal = bound["Engine.GameInfo:Tick", 0, "bl2_lifetime_pre"]
        self.assertIsNone(signal(self.world, SECRET, SECRET, None))
        for phase in ("pre", "post"):
            closed = bound["Engine.LocalPlayer:ViewportClosed", int(phase == "post"), "bl2_lifetime_" + phase]
            self.assertIsNone(closed(self.user, SECRET, SECRET, None))
            self.assertTrue(self.rows[-1]["same_user"])
            self.assertEqual(self.rows[-1]["registered"], 1)
        for base in ("Engine.GameViewportClient", "WillowGame.WillowGameViewportClient"):
            remove = bound[base + ":RemovePlayer", 0, "bl2_lifetime_pre"]
            self.assertIsNone(remove(object(), SECRET, SECRET, None))
        self.engine.GamePlayers.clear()
        self.user.ViewportClient = None
        self.assertIsNone(signal(self.world, SECRET, SECRET, None))
        self.assertEqual(self.rows[-1]["registered"], 0)
        self.assertFalse(self.rows[-1]["linked"])
        self.trial.next = 0
        self.trial.poll(self.world, self.engine, False, True)
        self.assertEqual(self.rows[-1]["result"], "user_detached")
        checks = [r for r in self.rows if r["action"] == "local_check"]
        self.assertEqual(checks[-1]["details"]["players"], 1)
        self.assertEqual(self.rows[-2], dict(action="local_coverage", failed=0, capped=False))
        self.assertEqual(bound, {})
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_view_control_without_player_ends_on_engine_detachment(self):
        self.view.bDisableWorldRendering = False
        self.trial.bind_view = self.trial.view_only = True
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
        self.assertIs(self.engine.GameViewport, self.view)
        self.assertTrue(self.view.bDisableWorldRendering)
        self.engine.GameViewport = None
        observer = Record(local_trial=self.trial)
        private_session.PrivateSession.observe_local_user(observer, self.world, self.engine)
        self.assertEqual(self.rows[-1]["result"], "view_detached")
        self.assertFalse(self.engine.GamePlayers)
        self.view.CreatePlayer.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_disposable_lifetime_flag_does_not_restore_registration(self):
        self.trial.retain = True
        self.view.ObjectFlags = 0x4000
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
        self.sdk.construct_object.assert_called_once_with(self.cls, self.engine, flags=0x4000)
        self.assertEqual(self.user.ObjectFlags, 0x4004)
        self.engine.GamePlayers.clear()
        self.user.ViewportClient = None
        self.trial.next = 0
        self.trial.poll(self.world, self.engine, False, True)
        self.assertEqual(self.rows[-1]["result"], "user_detached")
        self.assertEqual(self.engine.GamePlayers, [])
        self.view.CreatePlayer.assert_called_once_with(0, "", False)

    def test_retention_rejected_online(self):
        self.trial.retain = True
        self.trial.start(self.world, self.engine, online=True)
        self.assertEqual(self.rows[-1]["result"], "context")
        self.sdk.construct_object.assert_not_called()
        with patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline:
            for kwargs in (dict(local_user=True, spark_only=True), dict(inspect_offline=True),
                           dict(local_user=True, local_menu=True, inspect_offline=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, preflight=True, retain_local=True, **kwargs)
            online.assert_not_called()
            offline.assert_not_called()

    def setup_pair(self):
        trial = sp.MenuPairTrial(self.sdk, self.trial.log)
        self.world._path_name = lambda: "MenuMap.TheWorld"
        self.pc = Record(Name=SECRET, WorldInfo=self.world, Player=None, Pawn=None,
                         bDeleteMe=False, Class=Record(ClassDefaultObject=None))
        self.sdk.find_class.side_effect = lambda name: self.pc.Class if name == sp._CONTROLLER else self.cls
        self.world.Game.Spawn = Mock(return_value=self.pc)
        original = self.sdk.find_all
        self.sdk.find_all = lambda kind, exact: ([self.pc] if kind == "Engine.PlayerController"
                              and self.world.Game.Spawn.called else original(kind, exact))
        self.enterContext(patch.object(sp.StartupFiles, "matches", return_value=True))
        self.enterContext(patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}, clear=True))
        return trial

    def test_pair_is_only_in_menu_and_cannot_hold_a_pawn(self):
        trial = self.setup_pair()
        trial.start(self.world, self.engine)
        self.assertIs(self.user.Actor, self.pc)
        self.assertIs(self.pc.Player, self.user)
        self.assertIsNone(self.pc.Pawn)
        self.assertIsNone(trial.spark_test)
        self.pc.Pawn = object()
        trial.next = 0
        trial.poll(self.world, self.engine, False, True)
        self.assertEqual(self.rows[-1]["result"], "pair_lost")
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_do_not_reassign_an_existing_controller(self):
        trial = self.setup_pair()
        other = self.pc.Player = object()
        trial.start(self.world, self.engine)
        self.assertEqual(self.rows[-1]["result"], "controller")
        self.assertIs(other, self.pc.Player)
        self.assertIsNone(self.user.Actor)

    def test_paired_view_must_remain_attached_without_opening_a_window(self):
        trial = self.setup_pair()
        trial.bind_view = True
        self.view.bDisableWorldRendering = False
        trial.start(self.world, self.engine)
        self.assertIs(self.engine.GameViewport, self.view)
        self.assertTrue(self.view.bDisableWorldRendering)
        self.assertIs(self.user.Actor, self.pc)
        self.assertFalse(trial.done)
        self.engine.GameViewport = None
        trial.next = 0
        trial.poll(self.world, self.engine, False, True)
        self.assertEqual(self.rows[-1]["result"], "pair_lost")
        self.assertIsNone(self.engine.GameViewport)

    def test_pair_requires_offline(self):
        trial = self.setup_pair()
        trial.start(self.world, self.engine, online=True)
        self.sdk.construct_object.assert_not_called()
        with patch.object(runner, "snapshot") as online, self.assertRaises(ValueError):
            runner.launch(None, False, preflight=True, local_user=True, local_menu=True,
                          spark_only=True, pair_local=True)
        online.assert_not_called()

    def test_bind_view_does_not_render_or_replace_an_existing_view(self):
        self.trial.bind_view = True
        self.view.bDisableWorldRendering = False
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
            self.assertIs(self.engine.GameViewport, self.view)
            self.assertTrue(self.view.bDisableWorldRendering)
            self.view.CreatePlayer.assert_called_once_with(0, "", False)
            second = sp.LocalUserTrial(self.sdk, self.trial.log)
            second.bind_view = True
            second.start(self.world, self.engine)
            self.sdk.construct_object.assert_called_once()
            self.assertEqual(self.rows[-1]["result"], "context")

    def test_view_control_menu_stability_checks_do_not_create_a_player(self):
        trial = sp.MenuUserTrial(self.sdk, self.trial.log)
        trial.bind_view = trial.view_only = True
        self.view.bDisableWorldRendering = False
        self.world._path_name = lambda: "MenuMap.TheWorld"
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            trial.start(self.world, self.engine)
        trial.poll_view(self.world, self.engine)
        self.assertFalse(trial.done)
        trial.started -= 11
        trial.poll_view(self.world, self.engine)
        self.assertEqual(self.rows[-1]["result"], "view_stable")
        self.view.CreatePlayer.assert_not_called()

    def test_bound_menu_user_has_no_actor_and_cannot_travel(self):
        trial = sp.MenuUserTrial(self.sdk, self.trial.log)
        trial.bind_view = True
        self.view.bDisableWorldRendering = False
        self.world._path_name = lambda: "MenuMap.TheWorld"
        self.world.Game.GameInterface = Record(CurrentGameState=0)
        observer = Record(local_trial=trial)
        with patch.dict(os.environ, {"BL2_LOCAL_MENU": "1", "BL2_SERVICE_INSPECT": "1"}, clear=True), patch.object(
                private_session, "_private_session_state", return_value=("no_settings", None, None)):
            for _ in range(2):
                self.assertFalse(private_session.PrivateSession.release_menu(observer, self.world, self.engine))
        self.view.CreatePlayer.assert_called_once_with(0, "", False)
        self.assertIsNone(self.user.Actor)
        self.assertIsNone(trial.spark_test)
        self.assertEqual(self.engine.GamePlayers, [self.user])
        self.assertIs(self.engine.GameViewport, self.view)

    def test_view_control_must_stop_if_component_is_replaced(self):
        self.view.bDisableWorldRendering = False
        self.trial.bind_view = self.trial.view_only = True
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
        other = self.engine.GameViewport = object()
        self.trial.poll_view(self.world, self.engine)
        self.assertIs(self.engine.GameViewport, other)
        self.assertEqual(self.rows[-1]["result"], "view_context_changed")
        self.view.CreatePlayer.assert_not_called()

    def test_view_control_rejects_pair_and_online_modes(self):
        with patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline:
            for kwargs in (dict(spark_only=True, bind_view=True), dict(inspect_offline=True),
                           dict(inspect_offline=True, bind_view=True, pair_local=True, local_menu=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, local_user=True, preflight=True, view_only=True, **kwargs)
            offline.assert_not_called()
            online.assert_not_called()

    def test_view_api_does_not_read_native_structs_or_call_renderer(self):
        field = prop("Viewport", "StructProperty", Struct=Record(Name="Pointer"))
        raw = Mock(return_value=SECRET)
        view = Record(Class=Record(_find_prop=lambda _: field), _get_field=raw)
        client = prop("Client", "ObjectProperty")
        console = prop("ConsoleClass", "ClassProperty")
        engine = Record(Class=Record(_find_prop=lambda name: console if name == "ConsoleClass" else client),
                        _get_field=lambda p: SECRET if p == console else None)
        render = declaration("Engine.GameViewportClient:PostRender")
        def find_all(kind, exact=True):
            if kind == "Core.Function":
                return [render, declaration("UserMods.Client:CreateWindow"), declaration("Engine.Client:Other")]
            return [Record(Name="Default__Client")]
        api = sp.sp_view_api(Record(find_all=find_all), engine, view)
        self.assertEqual(api["view"]["Viewport"], dict(kind="StructProperty", struct="Pointer", present=None))
        self.assertFalse(api["engine"]["Client"]["present"])
        self.assertTrue(api["engine"]["ConsoleClass"]["present"])
        self.assertEqual(api["clients"], 0)
        self.assertEqual(list(api["functions"]), [render._path_name()])
        raw.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(api))

    def test_view_cannot_be_bound_online_or_combined_with_retention(self):
        with patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline:
            for kwargs in (dict(spark_only=True), dict(inspect_offline=True, retain_local=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, local_user=True, preflight=True, bind_view=True, **kwargs)
            offline.assert_not_called()
            online.assert_not_called()

    def test_registered_without_actor(self):
        with patch.object(sp._sp_clock, "monotonic", return_value=100.0) as clock:
            self.trial.start(self.world, self.engine)
            self.trial.start(self.world, self.engine)
            self.assertFalse(self.trial.done)
            clock.return_value += 1
            self.trial.poll(self.world, self.engine, False, True)
            self.trial.poll(self.world, self.engine, False, True)
            self.assertFalse(self.trial.done)
            clock.return_value += 2
            self.trial.poll(self.world, self.engine, False, True)
        self.assertEqual(self.trial.samples, 3)
        self.view.CreatePlayer.assert_called_once_with(0, "", False)
        self.cls.ClassDefaultObject.CreatePlayer.assert_not_called()
        self.assertEqual(self.rows[-1]["result"], "registered_without_actor")
        self.assertIsNone(self.engine.GameViewport)
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def initial_call(self, spawn):
        hooks = self.sdk.hooks = Record(Type=Record(PRE=0, POST=1), has_hook=Mock(return_value=True),
                                        add_hook=Mock(), remove_hook=Mock(), Block=object())
        fn = declaration("Engine.GameViewportClient:CreateInitialPlayer",
                         [prop("OutError", "StrProperty", 384), prop("ReturnValue", "BoolProperty", 1408)])
        def initial(error):
            callback = hooks.add_hook.call_args.args[-1]
            blocked = callback(self.view, Record(bSpawnActor=spawn, ControllerId=0), None, None)
            if blocked is not None:
                self.assertIs(blocked[0], hooks.Block)
                return False, SECRET
            self.view.CreatePlayer(0, "", False)
            return True, ""
        self.view.CreateInitialPlayer = Mock(func=fn, side_effect=initial)
        self.trial.initial = True
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
        hooks.remove_hook.assert_any_call(self.trial.viewport_type + ":CreatePlayer", 0, "bl2_initial_no_actor")
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_initial_call_uses_exactly_one_primary_user(self):
        self.initial_call(False)
        self.assertFalse(self.trial.done)
        self.view.CreatePlayer.assert_called_once_with(0, "", False)

    def test_initial_user_can_use_bound_component_without_actor(self):
        self.trial.bind_view = True
        self.view.bDisableWorldRendering = False
        self.initial_call(False)
        self.assertIs(self.engine.GameViewport, self.view)
        self.assertIsNone(self.user.Actor)
        self.view.CreatePlayer.assert_called_once_with(0, "", False)

    def test_initial_user_never_runs_in_empty_view_control(self):
        self.trial.bind_view = self.trial.view_only = self.trial.initial = True
        with patch.dict(os.environ, {"BL2_SERVICE_INSPECT": "1"}):
            self.trial.start(self.world, self.engine)
        self.sdk.construct_object.assert_not_called()
        self.assertEqual(self.rows[-1]["result"], "context")
        with self.assertRaises(ValueError):
            runner.launch(None, False, local_user=True, preflight=True, view_only=True,
                          bind_view=True, initial_local=True, inspect_offline=True)

    def test_initial_call_rejects_spawn_request(self):
        self.initial_call(True)
        self.view.CreatePlayer.assert_not_called()
        self.assertEqual(self.rows[-1]["result"], "initial")

    def test_requires_an_empty_dedicated(self):
        self.world.GRI.PRIArray = [object()]
        self.trial.start(self.world, self.engine)
        self.sdk.construct_object.assert_not_called()
        self.assertEqual(self.rows[-1]["result"], "context")

    def test_actor_is_not_a_valid_result(self):
        self.user.Actor = object()
        self.trial.start(self.world, self.engine)
        self.assertEqual(self.rows[-1]["result"], "verify")

    def test_menu_user_does_not_spawn_a_controller_or_survive_removal(self):
        trial = sp.MenuUserTrial(self.sdk, self.trial.log)
        trial.start(self.world, self.engine, online=True)
        self.sdk.construct_object.assert_not_called()
        self.world._path_name = lambda: "MenuMap.TheWorld"
        trial = sp.MenuUserTrial(self.sdk, self.trial.log)
        trial.start(self.world, self.engine, online=True)
        self.view.CreatePlayer.assert_called_once_with(0, "", False)
        self.assertFalse(trial.done)
        self.engine.GamePlayers.clear()
        self.user.ViewportClient = None
        trial.next = 0
        with patch.object(trial.spark_test, "tick") as tick:
            trial.poll(self.world, self.engine, True, True)
            tick.assert_not_called()
        self.assertEqual(self.rows[-1]["result"], "user_detached")
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_menu_user_is_never_an_independent_mode(self):
        with patch.object(runner.base, "snapshot") as offline, patch.object(runner, "snapshot") as online:
            for kwargs in (dict(inspect_offline=True, local_user=True), dict(spark_only=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, local_menu=True, preflight=True, **kwargs)
            offline.assert_not_called()
            online.assert_not_called()

    def test_menu_boundary_stays_closed_even_for_a_signed_in_steam_user(self):
        trial = Record(sent=False, start=Mock(), finish=Mock())
        probe = Record(local_trial=trial, menu_probe=Mock())
        api = Record(CurrentGameState=0, GetGameSettings=lambda key: None)
        sub = self.world.Game.OnlineSub
        sub.PlayerInterface = Record(GetLoginStatus=lambda slot: "LS_LoggedIn", IsLoggedIn=lambda slot: True)
        self.world.Game.GameInterface = api
        with patch.dict(os.environ, {"BL2_LOCAL_MENU": "1", "BL2_SPARK_PROBE": "1"}), patch.object(
                private_session, "_private_session_state", return_value=("no_settings", None, None)):
            self.assertFalse(private_session.PrivateSession.release_menu(probe, self.world, self.engine))
            trial.sent = True
            self.assertFalse(private_session.PrivateSession.release_menu(probe, self.world, self.engine))
        trial.start.assert_called_once_with(self.world, self.engine, online=True)
        trial.finish.assert_not_called()
        probe.menu_probe.assert_not_called()

    def test_never_log_engine_error_or_repeat(self):
        self.view.CreatePlayer.side_effect = ValueError(SECRET)
        self.trial.start(self.world, self.engine)
        self.trial.start(self.world, self.engine)
        self.view.CreatePlayer.assert_called_once()
        self.assertEqual(self.rows[-1]["result"], "create")
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_online_trial_cannot_open_a_session_or_ignore_a_join(self):
        self.trial.start(self.world, self.engine, online=True)
        self.assertFalse(self.trial.done)
        spark = self.trial.spark_test
        spark.sent, spark.phase, spark.completed_reads = True, "initialized", 3
        self.assertFalse(spark.private_probe_allowed(self.engine))
        self.world.Game.NumPlayers = 1
        self.trial.next = 0
        self.trial.poll(self.world, self.engine, True, True)
        self.assertEqual(self.rows[-1]["result"], "context_changed")

    def test_reject_incompatible_modes(self):
        with patch.object(runner.base, "snapshot") as offline, patch.object(runner, "snapshot") as online:
            for kwargs in (dict(create=True), dict(create=False, inspect_offline=True),
                           dict(create=False, preflight=True, spark_only=True, server_login=True),
                           dict(create=False, preflight=True, inspect_offline=True, spark_menu=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, local_user=True, **kwargs)
            offline.assert_not_called()
            online.assert_not_called()


class ServerLoginTests(unittest.TestCase):
    def setUp(self):
        self.sdk = Record(hooks=Record(Type=Record(POST=1), add_hook=Mock(return_value=True),
                                       has_hook=Mock(return_value=True)))
        self.rows = []
        self.probe = sp.ServerLogin(self.sdk, lambda **kw: self.rows.append(kw))
        self.method = Mock(return_value=False, func=declaration(sp.ServerLogin.process,
                           [prop("ReturnValue", "BoolProperty", 128 | 1280)]))
        game = Record(MaxPlayers=4, NumPlayers=0, ProcessServerLogin=self.method, OnlineSub=Record(Sessions=[]))
        self.world = Record(Game=game, NetMode=1, GRI=Record(PRIArray=[]), _path_name=lambda: "Caverns_P.TheWorld")
        self.spark = Record(IsTmsComplete=Mock(return_value=False))
        self.engine = Record(GamePlayers=[], SparkInterface=self.spark)
        self.clock = self.enterContext(patch.object(sp._sp_clock, "monotonic", return_value=0))

    def tick(self, **kw):
        return self.probe.tick(self.world, self.engine, **dict(dict(eligible=True, vacant=True, login=True), **kw))

    def test_native_call_once_no_arguments_no_login_override(self):
        for key in ("eligible", "vacant", "login"):
            self.assertFalse(self.tick(**{key: False}))
        for obj, key, value in ((self.world.Game.OnlineSub, "Sessions", [1]), (self.engine, "GamePlayers", [1]),
                                (self.world.GRI, "PRIArray", [1]), (self.world.Game, "MaxPlayers", 1),
                                (self.world.Game, "NumPlayers", 1), (self.world, "NetMode", 2)):
            with patch.object(obj, key, value):
                self.assertFalse(self.tick())
        self.method.assert_not_called()
        self.assertFalse(self.tick())
        self.clock.return_value = 16
        self.assertFalse(self.tick())
        self.assertFalse(self.tick())
        self.method.assert_called_once_with()
        self.assertEqual(self.probe.phase, "no_native_tms")

    def test_native_observation_and_authentication_are_separate(self):
        for path in (self.probe.process, self.probe.auto):
            self.probe = sp.ServerLogin(self.sdk, lambda **kw: self.rows.append(kw))
            self.probe.listener(path)(SECRET, SECRET, True, SECRET)
            self.assertFalse(self.tick())
            self.assertFalse(self.tick())
            self.method.assert_not_called()
            self.assertNotIn(SECRET, json.dumps(self.rows))
        self.spark.IsTmsComplete.return_value = True
        self.assertTrue(self.tick())
        self.assertEqual(self.probe.phase, "native_tms")

    def test_missing_hook_or_login_error_refuses_request(self):
        self.probe.listener("Engine.GameInfo:OnLoginFailed")(None, SECRET, None, None)
        self.assertFalse(self.tick())
        self.sdk.hooks.has_hook.return_value = False
        self.probe = sp.ServerLogin(self.sdk, lambda **kw: self.rows.append(kw))
        self.assertFalse(self.tick())
        self.method.assert_not_called()

    def test_signature_and_changed_context(self):
        with patch.object(self.method, "func", declaration("Engine.GameInfo:Other")):
            self.assertFalse(self.tick())
        self.assertEqual(self.probe.phase, "signature")
        self.method.assert_not_called()
        self.probe = sp.ServerLogin(self.sdk, lambda **kw: self.rows.append(kw))
        self.assertFalse(self.tick())
        self.assertFalse(self.tick(login=False))
        self.assertEqual(self.probe.phase, "context_changed")

    def test_reject_other_profiles_and_invites(self):
        with patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline:
            for kw in ({}, dict(preflight=True, inspect_offline=True), dict(spark_only=True),
                       dict(preflight=True, spark_menu=True), dict(preflight=True, spark_private=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, server_login=True, **kw)
            with patch.dict(os.environ, {"BL2_INVITE_FRIEND": SECRET}), self.assertRaises(ValueError):
                runner.launch(None, False, server_login=True, preflight=True, spark_only=True)
            online.assert_not_called()
            offline.assert_not_called()


class SparkPathTests(unittest.TestCase):
    def test_service_declarations_only_for_empty_four_slot_dedicated(self):
        desc = declaration("OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:GetLoginStatus",
                           [prop(SECRET, "ByteProperty")])
        desc.FunctionFlags = 0
        server = declaration("GearboxFramework.GameServerService:InitServer")
        others = [declaration(name) for name in (
            "UserMods.OnlineSubsystem:GameServerLogin", "Engine.Profile:Login",
            "Engine.OnlineAuthInterface:GetServerAuthTicket", "WillowGame.SparkService:LoginWithToken",
            "WillowGame.WillowPlayerController:GetLoginStatus/" + SECRET)]
        sdk = Record(find_all=Mock(return_value=[desc, server, *others]))
        sub = Record(Class=Record(_path_name=lambda: "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks"),
                     GetLoginStatus=Mock(), Name=SECRET)
        game = Record(OnlineSub=sub, MaxPlayers=4, NumPlayers=0)
        world = Record(NetMode=1, GRI=Record(PRIArray=[]), Game=game)
        engine = Record(GamePlayers=[])
        for obj, key, value in ((world, "NetMode", 2), (game, "NumPlayers", 1), (game, "MaxPlayers", 1),
                                (engine, "GamePlayers", [1]), (world.GRI, "PRIArray", [1])):
            with patch.object(obj, key, value):
                self.assertIsNone(sp.sp_service_routes(sdk, world, engine))
        sdk.find_all.assert_not_called()
        data = sp.sp_service_routes(sdk, world, engine)
        self.assertEqual(set(data["functions"]), {server._path_name(), desc._path_name()})
        self.assertFalse(data["truncated"])
        self.assertFalse(data["functions"][desc._path_name()]["static"])
        self.assertEqual(set(data["services"]), {"subsystem"})
        self.assertNotIn(SECRET, json.dumps(data))
        sub.GetLoginStatus.assert_not_called()

    def test_local_class_declarations_are_not_a_live_viewport(self):
        create = declaration("Engine.GameViewportClient:CreatePlayer",
                             [prop(SECRET, "IntProperty"), prop(SECRET, "StrProperty", 384),
                              prop(SECRET, "BoolProperty"), prop(SECRET, "ObjectProperty", 1408)])
        add = declaration("WillowGame.WillowGameEngine:AddLocalPlayer")
        extra = declaration("UserMods.GameViewportClient:CreatePlayer")
        default = Record(Name="Default__WillowGameViewportClient", CreatePlayer=Mock())
        def find_all(kind, exact=True):
            return [create, add, extra] if kind == "Core.Function" else [default]
        engine = Record(GamePlayers=[], GameViewport=None, LocalPlayerClass=object())
        world = Record(NetMode=1, GRI=Record(PRIArray=[]), Game=Record(MaxPlayers=4, NumPlayers=0))
        data = sp.sp_service_routes(Record(find_all=find_all), world, engine)
        self.assertEqual(set(data["functions"]), {create._path_name(), add._path_name()})
        self.assertEqual(data["local_context"], dict(registered=0, players=0, controllers=0,
                         viewports=0, viewport_assigned=False, viewport_live=False, player_class=True))
        default.CreatePlayer.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(data))

    def test_live_viewport_and_read_errors_are_distinct(self):
        viewport = Record(Name=SECRET, Class=Record(ClassDefaultObject=None), CreatePlayer=Mock())
        engine = Record(GamePlayers=[], GameViewport=viewport)
        def find_all(kind, exact=True):
            self.assertFalse(exact)
            if kind == "Engine.LocalPlayer":
                raise ValueError(SECRET)
            return [viewport] if kind == "Engine.GameViewportClient" else []
        sdk = Record(find_all=find_all)
        result = sp._sp_local_context(sdk, engine)
        self.assertTrue(result["viewport_live"])
        self.assertEqual(result["viewports"], 1)
        self.assertIsNone(result["players"])
        self.assertIsNone(result["player_class"])
        del engine.GameViewport
        self.assertIsNone(sp._sp_local_context(sdk, engine)["viewport_live"])
        viewport.CreatePlayer.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(result))

    def test_inventory_cannot_be_combined_with_login_or_session_creation(self):
        with patch.object(runner.base, "snapshot") as offline, patch.object(runner, "snapshot") as online:
            for kwargs in (dict(create=True), dict(create=False, spark_only=True),
                           dict(create=False, spark_private=True), dict(create=False, spark_menu=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, preflight=True, inspect_offline=True, **kwargs)
            offline.assert_not_called()
            online.assert_not_called()

    def test_select_static_declarations_and_exclude_unrelated_user_classes(self):
        path = "WillowGame.LobbyGFxMovie:OnSparkInitialized"
        fn = declaration(path, [prop(SECRET, "BoolProperty"), prop(SECRET, "StrProperty", 0)])
        excluded = [declaration("UserMods.UserProfile:OnSparkInitialized"),
                    declaration("WillowGame.UserProfile:GetUserName"),
                    declaration("WillowGame.UserProfile.Transient:OnSparkInitialized"),
                    declaration("Engine.UserProfile:OnSparkInitialized/PRIVATE_VALUE")]
        calls = []

        def find_all(key):
            calls.append(key)
            if key == "Core.Function":
                return [fn, *excluded]
            return [Record(Name="Default__LobbyGFxMovie"), Record(Name=SECRET)]

        desc = declaration("Engine.SparkInterface:StartSparkInitialization", [
            prop("SparkInitializedDelegate", "DelegateProperty", Signature=fn),
            prop(SECRET, "DelegateProperty", Signature=fn)])
        start = Mock(func=desc)
        engine = Record(GamePlayers=[], SparkInterface=Record(StartSparkInitialization=start))
        report = sp.spark_path(Record(find_all=find_all), engine)
        self.assertEqual(calls, ["Core.Function", "WillowGame.LobbyGFxMovie"])
        self.assertEqual(report["functions"], {path: [("BoolProperty", 0)]})
        self.assertEqual(report["signatures"], {"SparkInitializedDelegate": [("BoolProperty", 0)]})
        self.assertEqual(report["live"], {"WillowGame.LobbyGFxMovie": 1})
        self.assertEqual(report["locals"], 0)
        self.assertNotIn(SECRET, json.dumps(report))
        start.assert_not_called()

    def test_delegate_metadata_only_and_no_invocation(self):
        fn = declaration("Engine.SparkInterface:OnSparkInitialized", [
            prop(SECRET, "BoolProperty", 128 | 1024), prop("Other", "StrProperty", 128 | 256)])
        owner = Record(Class=Record(Name="SparkInterface"), Name=SECRET, Account=SECRET)
        bound = Mock(object=owner, func=fn)
        args = Record(SparkInitializedDelegate=bound, Unexpected=SECRET)
        report = sp.sp_bindings(args)
        self.assertEqual(set(report), set(sp.SPARK_DELEGATES))
        self.assertEqual(report["SparkInitializedDelegate"],
                         dict(owner="SparkInterface", method="OnSparkInitialized",
                              checked=[("BoolProperty", 1024), ("StrProperty", 256)]))
        self.assertIsNone(report["EntitlementsUpdatedDelegate"])
        self.assertNotIn(SECRET, json.dumps(report))
        bound.assert_not_called()
        self.assertIsNone(sp.sp_label("owner@example.invalid"))
        self.assertIsNone(sp.sp_label("x" * 82))

    def test_failed_reads_stay_unknown_and_exceptions_do_not_leak(self):
        path = "Engine.SparkInterface:OnSparkInitialized"
        broken = Mock(side_effect=RuntimeError(SECRET))
        fn = declaration(path)
        fn._properties = broken
        engine = Record(SparkInterface=Record(StartSparkInitialization=Record(
            _func=Record(_properties=lambda: [prop("SparkInitializedDelegate",
                                                   "DelegateProperty", Signature=fn)]))))
        sdk = Record(find_all=lambda key: [fn] if key == "Core.Function" else broken())
        report = sp.spark_path(sdk, engine)
        self.assertIsNone(report["live"]["Engine.SparkInterface"])
        self.assertIsNone(report["functions"][path])
        self.assertIsNone(report["signatures"]["SparkInitializedDelegate"])
        self.assertIsNone(report["locals"])
        self.assertNotIn(SECRET, json.dumps(report))


class StartupTraceTests(unittest.TestCase):
    download = "WillowGame.WillowGFxMoviePressStart:DownloadPatcherFiles"
    complete = "WillowGame.WillowGFxMoviePressStart:PatcherDownloadProcessComplete"
    notify = "GearboxFramework.SparkInterfaceImpl:SetTmsComplete"

    def install(self, failed=None, spark=None):
        self.rows, self.callbacks, self.removed = [], {}, []

        def add(path, phase, tag, callback):
            if (path, phase) == failed:
                raise RuntimeError(SECRET)
            self.callbacks[path, phase] = callback
            return True

        def remove(path, phase, tag):
            self.removed.append(self.callbacks.pop((path, phase)))
            return True

        hooks = Record(Type=Record(PRE=0, POST=1, POST_UNCONDITIONAL=2), add_hook=add, remove_hook=remove,
                       has_hook=lambda path, phase, tag: (path, phase) in self.callbacks)
        sdk = Record(hooks=hooks, find_object=lambda *args: Record(SparkInterface=spark))
        sp.sp_press_trace(sdk, lambda **v: self.rows.append(v))

    def observe(self, path, phase, result=SECRET):
        owner = "SparkInterfaceSteamworks" if path == self.notify else "WillowGFxMoviePressStart"
        obj = Record(Name=SECRET, Class=Record(Name=owner), CurrentStartupStep=Record(name="Download"))
        fn = Mock(func=declaration(path, [prop(SECRET, "StrProperty")]))
        self.assertIsNone(self.callbacks[path, phase](obj, Record(File=SECRET), result, fn))
        fn.assert_not_called()

    def test_nested_callback_identifies_observed_containers_without_payloads(self):
        self.install()
        for path in (self.download, self.complete, self.notify):
            self.observe(path, 0)
        for path in (self.notify, self.complete, self.download):
            self.observe(path, 2, False if path == self.download else SECRET)
        self.assertEqual([r["depth"] for r in self.rows[1:]], [1, 2, 3, 2, 1, 0])
        self.assertEqual(self.rows[1]["startup"], "Download")
        self.assertEqual(self.rows[3]["outer"], [self.download, self.complete])
        self.assertEqual(self.rows[3]["receiver"], "SparkInterfaceSteamworks")
        self.assertEqual(self.rows[3]["signature"], [("StrProperty", 0)])
        self.assertNotIn("boolean", self.rows[4])
        self.assertIs(self.rows[-1]["boolean"], False)
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_missing_pre_leaves_post_inert_and_preserves_other_pairs(self):
        self.install(failed=(self.complete, 0))
        self.assertNotIn(self.complete, self.rows[0]["installed"])
        self.assertIn(self.notify, self.rows[0]["installed"])
        self.observe(self.download, 0)
        self.observe(self.complete, 2)
        self.observe(self.notify, 0)
        self.assertEqual(self.rows[-1]["outer"], [self.download])
        self.observe(self.notify, 2)
        self.observe(self.download, 2)
        self.assertEqual(len(self.rows), 5)
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_mismatched_exit_discards_stale_containers(self):
        self.install()
        self.observe(self.download, 0)
        self.observe(self.complete, 0)
        self.observe(self.download, 2)
        self.assertTrue(self.rows[-1]["gap"])
        self.observe(self.notify, 0)
        self.assertEqual(self.rows[-1]["outer"], [])

    def test_controller_checks_are_passive_scoped_and_follow_steamworks_override(self):
        path = "WillowGame.WillowPlayerController:DownloadPatcherFiles"
        request = "OnlineSubsystemSteamworks.SparkInterfaceSteamworks:IssueSparkRequest"
        file_name = "GearboxFramework.SparkInterfaceImpl:GetDownloadPatcherFileName"
        local = "Engine.Controller:IsLocalController"
        login = "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:GetLoginStatus"
        spark = Record(IssueSparkRequest=Mock(func=declaration(request)),
                       GetDownloadPatcherFileName=Mock(func=declaration(file_name)),
                       IsSparkEnabled=Mock(func=declaration(SECRET + ":IsSparkEnabled")))
        sub = Record(PlayerInterface=Record(GetLoginStatus=Mock(func=declaration(login))))
        pc = Record(Name=SECRET, Class=Record(Name="WillowPlayerController"),
                    WorldInfo=Record(Game=Record(OnlineSub=sub), NetMode=1),
                    Player=None, Pawn=None, PlayerReplicationInfo=object(),
                    OnlineSub=sub, PlayerInterface=sub.PlayerInterface,
                    IsLocalController=Mock(func=declaration(local)))
        self.install(spark=spark)
        self.assertNotIn((request, 1), self.callbacks)
        self.assertIsNone(self.callbacks[path, 0](pc, None, None, None))
        self.assertEqual(self.rows[-1]["context"], dict(player=False, pawn=False, pri=True, dedicated=True,
                         subsystem=True, player_interface=True, same_subsystem=True, same_player_interface=True))
        self.assertCountEqual(self.rows[-1]["monitored"], [local, request, file_name, login])
        for key, value in ((local, False), (login, Record(name="LS_LoggedIn")), (file_name, SECRET),
                           (request, Record(payload=SECRET)), (login, Record(name=SECRET))):
            self.assertIsNone(self.callbacks[key, 1](pc, Record(data=SECRET), value, None))
        self.assertIsNone(self.callbacks[path, 2](pc, None, SECRET, None))
        for previous in self.removed:
            previous(pc, None, False, None)
        self.assertEqual(self.rows[-1]["checks"], [dict(path=local, boolean=False), dict(path=login, logged_in=True),
                         dict(path=file_name, has_name=True), dict(path=request), dict(path=login)])
        self.assertEqual(len(self.removed), 4)
        self.assertNotIn((request, 1), self.callbacks)
        self.assertNotIn(SECRET, json.dumps(self.rows))
        for fn in (pc.IsLocalController, spark.IssueSparkRequest, spark.GetDownloadPatcherFileName,
                   sub.PlayerInterface.GetLoginStatus, spark.IsSparkEnabled):
            fn.assert_not_called()

    def test_controller_gap_closes_temporary_observers(self):
        path = "WillowGame.WillowPlayerController:DownloadPatcherFiles"
        route = "GearboxFramework.SparkInterfaceImpl:IsTmsComplete"
        self.install(spark=Record(IsTmsComplete=Mock(func=declaration(route))))
        self.observe(path, 0)
        self.assertIn((route, 1), self.callbacks)
        self.observe(self.complete, 2)
        self.assertTrue(self.rows[-1]["gap"])
        self.assertNotIn((route, 1), self.callbacks)

    def test_inventory_includes_subclasses_excludes_defaults_and_hides_values(self):
        download = declaration(self.download, [prop(SECRET, "BoolProperty")])
        download.FunctionFlags = 0x2000
        unrelated = declaration("WillowGame.WillowGFxMoviePressStart:" + SECRET)

        def find_all(kind, exact=True):
            if kind == "Core.Function":
                return [download, unrelated, declaration(self.notify)]
            if kind == "Engine.IniLocPatcher":
                raise RuntimeError(SECRET)
            objects = [Record(Name="Default__" + SECRET, Class=Record(Name="DefaultType"))]
            if not exact and kind == "GearboxFramework.SparkInterfaceImpl":
                objects.append(Record(Name=SECRET, Class=Record(Name="SparkInterfaceSteamworks")))
            return objects

        report = sp.sp_tms_info(Record(find_all=find_all))
        self.assertEqual(report["instances"]["WillowGame.WillowGFxMoviePressStart"], {})
        self.assertIsNone(report["instances"]["Engine.IniLocPatcher"])
        self.assertEqual(report["instances"]["GearboxFramework.SparkInterfaceImpl"],
                         {"SparkInterfaceSteamworks": 1})
        self.assertEqual(report["methods"], {"DownloadPatcherFiles": dict(params=[("BoolProperty", 0)],
                                                                         static=True)})
        self.assertNotIn(SECRET, json.dumps(report))


class ControllerFilesTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.hooks = Record(Type=Record(POST=1), add_hook=Mock(), has_hook=Mock(return_value=True))
        download = "WillowGame.WillowPlayerController:DownloadPatcherFiles"
        default = Record(Name="Default__WillowPlayerController", DownloadPatcherFiles=Mock(func=declaration(download)))
        self.cls = Record(ClassDefaultObject=default)
        self.sdk = Record(hooks=self.hooks, find_class=Mock(return_value=self.cls),
                          find_all=Mock(return_value=[default]))
        self.engine = Record(GamePlayers=[])
        self.game = Record(NumPlayers=0, MaxPlayers=1, OnlineSub=Record(Sessions=[]))
        self.world = Record(NetMode=1, Game=self.game, GRI=Record(PRIArray=[]),
                            _path_name=lambda: "MenuMap.TheWorld")
        self.pc = Record(Name=SECRET, Class=self.cls, Player=None, Pawn=None, WorldInfo=self.world,
                         bDeleteMe=False, DownloadPatcherFiles=Mock(func=declaration(download)))
        optional = ("ObjectProperty", "NameProperty", "StructProperty", "StructProperty",
                    "ObjectProperty", "BoolProperty")
        shape = [prop(SECRET, "ClassProperty"), *[prop(SECRET, kind, 128 | 16) for kind in optional],
                 prop("ReturnValue", "ObjectProperty", 128 | 1280)]
        self.game.Spawn = Mock(func=declaration("Engine.Actor:Spawn", shape), return_value=self.pc)
        check = declaration("GearboxFramework.SparkInterfaceImpl:IsTmsComplete",
                            [prop("ReturnValue", "BoolProperty", 128 | 1280)])
        self.spark = Record(IsTmsComplete=Mock(func=check, return_value=False), SetTmsComplete=Mock())

    def probe(self):
        return sp.ControllerFiles(self.sdk, lambda **v: self.rows.append(v), self.world)

    def tearDown(self):
        self.assertNotIn(SECRET, json.dumps(self.rows))
        self.spark.SetTmsComplete.assert_not_called()
        self.cls.ClassDefaultObject.DownloadPatcherFiles.assert_not_called()

    def test_refuse_wrong_map_mode_slots_players_and_sessions(self):
        for owner, key, value in ((self.world, "_path_name", lambda: "Interlude_P.TheWorld"),
                                  (self.world, "NetMode", 2), (self.game, "MaxPlayers", 2),
                                  (self.game, "NumPlayers", 1), (self.engine, "GamePlayers", [SECRET]),
                                  (self.game.OnlineSub, "Sessions", [SECRET])):
            with self.subTest(field=key), patch.object(owner, key, value):
                self.assertEqual(self.probe().poll(self.spark, self.engine), "controller_context_lost")
        self.game.Spawn.assert_not_called()

    def test_refuse_existing_controller_or_roster(self):
        with patch.object(self.world.GRI, "PRIArray", [SECRET]):
            self.assertEqual(self.probe().poll(self.spark, self.engine), "controller_busy")
        self.sdk.find_all.return_value.append(Record(Name=SECRET))
        self.assertEqual(self.probe().poll(self.spark, self.engine), "controller_busy")
        self.game.Spawn.assert_not_called()

    def test_reject_foreign_player_pawn_world_and_deleted_controller(self):
        for key, value in (("Player", object()), ("Pawn", object()), ("WorldInfo", object()), ("bDeleteMe", True)):
            with self.subTest(field=key), patch.object(self.pc, key, value):
                self.assertEqual(self.probe().poll(self.spark, self.engine), "controller_unavailable")
        self.pc.DownloadPatcherFiles.assert_not_called()

    def test_invalid_spawn_parameter_flags_prevent_request(self):
        self.game.Spawn.func._properties()[1].PropertyFlags = 128
        self.assertEqual(self.probe().poll(self.spark, self.engine), "unverified_controller_api")
        self.game.Spawn.assert_not_called()

    def begin(self):
        probe = self.probe()
        self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
        callbacks = {v.args[0].partition(":")[-1]: v.args[3] for v in self.hooks.add_hook.call_args_list}
        self.assertIsNone(callbacks["GetDownloadPatcherFileName"](self.spark, None, SECRET, None))
        return probe, callbacks

    def test_only_matching_native_notifications_and_two_readings_allow_completion(self):
        probe, cb = self.begin()
        cb["OnDownloadedPatcherFile"](object(), Record(bWasSuccessful=False), SECRET, None)
        cb["OnDownloadPatcherFilesComplete"](object(), None, None, None)
        cb["SetTmsComplete"](object(), None, None, None)
        self.assertFalse(probe.failed or probe.notified or probe.completed)
        cb["OnDownloadedPatcherFile"](self.pc, Record(bWasSuccessful=True, File=SECRET), SECRET, None)
        cb["SetTmsComplete"](self.spark, None, None, None)
        self.spark.IsTmsComplete.return_value = True
        self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
        cb["OnDownloadPatcherFilesComplete"](self.pc, None, None, None)
        self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
        self.assertEqual(probe.poll(self.spark, self.engine), "ready")
        self.game.Spawn.assert_called_once_with(self.cls)
        self.pc.DownloadPatcherFiles.assert_called_once_with()

    def test_completion_without_tms_or_failed_file_is_not_success(self):
        probe, cb = self.begin()
        cb["DownloadPatcherFilesComplete"](self.pc, None, None, None)
        self.assertEqual(probe.poll(self.spark, self.engine), "controller_no_result")
        probe, cb = self.begin()
        cb["OnDownloadedPatcherFile"](self.pc, Record(bWasSuccessful=False, File=SECRET), SECRET, None)
        self.assertEqual(probe.poll(self.spark, self.engine), "controller_no_result")

    def test_only_the_unowned_controllers_own_roster_entry_is_allowed(self):
        probe, cb = self.begin()
        self.pc.PlayerReplicationInfo = object()
        self.world.GRI.PRIArray = [self.pc.PlayerReplicationInfo]
        self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
        self.world.GRI.PRIArray = [object()]
        self.assertEqual(probe.poll(self.spark, self.engine), "controller_context_lost")

    def test_controller_response_window_starts_at_request_after_setup_delay(self):
        with patch.object(sp._sp_clock, "monotonic", return_value=100.0) as now:
            self.game.Spawn.side_effect = lambda cls: self.delay_spawn(now)
            probe, _ = self.begin()
            now.return_value = 115.3
            self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
            now.return_value = 130.0
            self.assertEqual(probe.poll(self.spark, self.engine), "controller_timeout")
            self.pc.DownloadPatcherFiles.assert_called_once_with()

    def delay_spawn(self, now):
        now.return_value = 114.879
        return self.pc

    def test_no_travel_for_any_controller_outcome(self):
        from experiments.windows import private_session as session
        probe = Record(menu_probe=Mock())
        with patch.dict(os.environ, {"BL2_SPARK_CONTROLLER": "1"}, clear=True):
            for value in (None, True, False):
                probe.menu_probe.return_value = value
                self.assertIs(session.PrivateSession.release_menu(probe, self.world, self.engine), False)

    def test_listener_only_in_controller_test_and_only_on_its_own_movie(self):
        with self.assertRaises(ValueError):
            runner.launch(None, False, spark_menu=True, menu_listener=True)
        controller = self.pc
        method = "WillowGame.WillowPlayerController:AddDownloadPatcherFilesCompleteDelegate"
        fields = [prop("Complete", "DelegateProperty", Signature=declaration("Callback"))]
        controller.AddDownloadPatcherFilesCompleteDelegate = Mock(func=declaration(method, fields))
        cls = Record(ClassDefaultObject=object())
        movie = Record(Class=cls, **{k: Mock(func=declaration(sp._PRESS + ":" + k))
                                     for k in ("GotoNextStartupStep", "PatcherDownloadProcessComplete")})
        self.hooks.Block = object()
        self.hooks.Type.PRE = 0
        self.sdk.find_class.side_effect = lambda name: cls if name == sp._PRESS else self.cls
        self.sdk.construct_object = Mock(return_value=movie)
        with patch.dict(os.environ, {"BL2_MENU_LISTENER": "1"}, clear=True):
            probe = self.probe()
            self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
            controller.DownloadPatcherFiles.assert_not_called()
            probe.since -= 5
            self.assertEqual(probe.poll(self.spark, self.engine), "waiting")
            cb = {v.args[0].partition(":")[-1]: v.args[3] for v in self.hooks.add_hook.call_args_list}
            controller.DownloadPatcherFiles.assert_called_once_with()
            controller.AddDownloadPatcherFilesCompleteDelegate.assert_called_once_with(movie.PatcherDownloadProcessComplete)
            movie.PatcherDownloadProcessComplete.assert_not_called()
            self.assertIsNone(cb["GotoNextStartupStep"](controller, None, None, None))
            self.assertIs(cb["GotoNextStartupStep"](movie, None, None, None), self.hooks.Block)
            self.assertIsNone(cb["PatcherDownloadProcessComplete"](movie, None, None, None))
            self.assertTrue(probe.listener.completed)
            self.assertFalse(probe.notified)


class SparkTrialTests(unittest.TestCase):
    def setUp(self):
        prefix = "GearboxFramework.SparkInterfaceImpl:"
        kinds = ["ByteProperty", None, "ObjectProperty"]
        inputs = [prop("ControllerId", "ByteProperty")]
        for key, kind in zip(sp.SPARK_DELEGATES, kinds):
            signature = declaration(key, [] if not kind else [prop(SECRET, kind)])
            inputs.append(prop(key, "DelegateProperty", Signature=signature))
        self.request = Mock(func=declaration(prefix + "StartSparkInitialization", inputs))
        self.ack = Mock(func=declaration(prefix + "OnSparkInitialized", [prop("Result", "ByteProperty")]))
        self.spark = Record(StartSparkInitialization=self.request, OnSparkInitialized=self.ack,
                            SparkInitialization=None, IsShiftEnabled=lambda: True, IsSparkEnabled=lambda: False)
        self.engine = Record(SparkInterface=self.spark, GamePlayers=[])
        self.world = Record(NetMode=1, Game=Record(NumPlayers=0, MaxPlayers=1))
        self.hooks = Record(Type=Record(POST=1), add_hook=Mock(), has_hook=Mock(return_value=True))
        self.rows = []
        self.trial = sp.SparkTrial(Record(hooks=self.hooks), lambda **v: self.rows.append(v))

    def tick(self, approved=True, free=True):
        self.trial.tick(self.world, self.engine, approved=approved, free=free)

    def test_surface_switches_stay_on_offline_dedicated_only(self):
        args = ["server", "Caverns_P", "-unattended"]
        for mode, extra in (("baseline", []), ("offscreen", ["-RenderOffScreen"]), ("nullrhi", ["-NullRHI"])):
            self.assertEqual(runner.surface_args(args, mode), args + extra)
        for bad in (["client", "-unattended"], ["server"], args + ["-NULLRHI"]):
            with self.assertRaises(ValueError):
                runner.surface_args(bad, "offscreen")
        with patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline:
            for args in (dict(surface_mode="offscreen", spark_only=True),
                         dict(surface_mode="other", inspect_offline=True),
                         dict(surface_mode="nullrhi", inspect_offline=True, local_user=True),
                         dict(trace_decision=True, inspect_offline=True),
                         dict(trace_decision=True, spark_only=True, local_user=True),
                         dict(trace_decision=True, spark_only=True, server_login=True)):
                with self.assertRaises(ValueError):
                    runner.launch(None, False, preflight=True, **args)
            online.assert_not_called()
            offline.assert_not_called()

    def setup_decision(self):
        self.enterContext(patch.dict(os.environ, {"BL2_TRACE_DECISION": "1", "BL2_SPARK_PROBE": "1"}, clear=True))
        self.engine.Client = self.engine.GameViewport = None
        self.world.GRI = Record(PRIArray=[])
        self.world.Game.OnlineSub = Record(Sessions=[])
        self.world.Game.MaxPlayers = self.trial.capacity = 4
        self.world._path_name = lambda: "Caverns_P.TheWorld"
        self.trial.sdk.find_all = Mock(return_value=[])
        self.decision = Mock(ready=True)
        self.enterContext(patch.object(sp, "SparkDecision", return_value=self.decision, create=True))

    def test_no_view_decision_closes_at_return_without_retry(self):
        self.setup_decision()
        self.tick(approved=False)
        self.request.assert_not_called()
        self.tick()
        self.tick()
        self.request.assert_called_once_with(0, None, None, None)
        self.decision.close.assert_called_once()
        self.assertEqual([r["stage"] for r in self.rows if r["action"] == "sp_no_view"], ["before", "after"])
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_no_view_decision_closes_on_exception(self):
        self.setup_decision()
        self.request.side_effect = ValueError(SECRET)
        self.tick()
        self.tick()
        self.decision.close.assert_called_once()
        self.request.assert_called_once()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_incomplete_optional_trace_does_not_replace_login_or_authorize_retry(self):
        self.setup_decision()
        self.decision.ready = False
        self.tick(approved=False)
        self.tick(free=False)
        self.request.assert_not_called()
        self.tick()
        self.tick()
        self.request.assert_called_once_with(0, None, None, None)
        self.decision.close.assert_called_once()
        self.assertIn("sp_decision_unavailable", [r["action"] for r in self.rows])

    def test_trace_does_not_replace_mandatory_callback(self):
        self.setup_decision()
        self.hooks.has_hook.return_value = False
        self.tick()
        self.request.assert_not_called()
        self.assertEqual(self.trial.phase, "unverified_api")

    def test_decision_observes_only_the_synchronous_timeline_window(self):
        self.setup_decision()
        observed = []
        def listen(sdk, emit, get_spark):
            observed.append(emit)
            emit(installed=[])
        def during_call(*args):
            observed[0](method="StartProcess", phase="pre")
            observed[0](method="StartProcess", phase="post", boolean=False)
        self.request.side_effect = during_call
        with patch.object(sp, "sp_timeline", side_effect=listen):
            self.tick()
        observed[0](method="StartProcess", phase="pre")
        self.assertEqual([call.args for call in self.decision.observe.call_args_list],
                         [("StartProcess", "pre", None), ("StartProcess", "post", False)])
        self.decision.close.assert_called_once()
        self.assertIsNone(self.trial.decision)

    def test_no_view_decision_detaches_on_log_error(self):
        self.setup_decision()
        def partial_log(**row):
            if row["action"] == "sp_setup":
                raise OSError(SECRET)
            self.rows.append(row)
        self.trial.log = partial_log
        self.tick()
        self.decision.close.assert_called_once()
        self.request.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_no_view_decision_rejects_viewport_or_controller(self):
        self.setup_decision()
        for field in ("GameViewport", "Client"):
            with patch.object(self.engine, field, object()):
                self.assertFalse(self.trial.decision_context(self.world, self.engine))
        self.trial.sdk.find_all.side_effect = lambda cls, exact: [Record()] if cls == "Engine.PlayerController" else []
        self.tick()
        self.request.assert_not_called()
        self.assertEqual(self.trial.phase, "viewport_or_context_changed")

    def setup_files(self):
        self.enterContext(patch.dict(os.environ, {"BL2_SPARK_PROBE": "1", "BL2_SPARK_FILES": "1"}, clear=True))
        def method(kind, name, args=()):
            fn = declaration(kind + ":" + name, args)
            fn.FunctionFlags = 0
            return Mock(func=fn)
        default = Record(**{k: method(sp._PRESS, k) for k in (
            "DownloadPatcherFiles", "GotoNextStartupStep", "PatcherDownloadProcessComplete")})
        cls = Record(ClassDefaultObject=default)
        self.movie = Record(Class=cls, DownloadPatcherFiles=method(sp._PRESS, "DownloadPatcherFiles"))
        self.hooks.Block = object()
        self.hooks.Type.PRE = 0
        self.trial.sdk.find_class = Mock(return_value=cls)
        self.trial.sdk.find_all = Mock(return_value=[])
        self.trial.sdk.construct_object = Mock(return_value=self.movie)
        self.spark.SetTmsComplete = method(sp._SPARK_IMPL, "SetTmsComplete")
        self.spark.IsTmsComplete = method(sp._SPARK_IMPL, "IsTmsComplete",
                                         [prop("ReturnValue", "BoolProperty", 128 | 1280)])
        self.spark.IsTmsComplete.return_value = False

    def file_callbacks(self):
        return {v.args[0].partition(":")[-1]: v.args[3] for v in self.hooks.add_hook.call_args_list}

    def test_only_stock_files_then_two_native_confirmations_before_spark(self):
        self.setup_files()
        self.tick()
        cb = self.file_callbacks()
        self.assertIsNone(cb["GotoNextStartupStep"](object(), None, None, None))
        self.assertIs(cb["GotoNextStartupStep"](self.movie, None, None, None), self.hooks.Block)
        self.assertIs(cb["CreateSession"](self.movie, None, None, None), self.hooks.Block)
        self.spark.IsTmsComplete.return_value = True
        cb["SetTmsComplete"](object(), None, None, None)
        cb["PatcherDownloadProcessComplete"](object(), None, None, None)
        self.tick()
        self.tick()
        self.request.assert_not_called()
        self.assertIsNone(cb["SetTmsComplete"](self.spark, None, None, None))
        self.tick()
        self.tick()
        self.request.assert_not_called()
        self.assertIsNone(cb["PatcherDownloadProcessComplete"](self.movie, None, None, None))
        self.tick()
        self.request.assert_not_called()
        self.tick()
        self.request.assert_called_once_with(0, None, None, None)
        self.movie.DownloadPatcherFiles.assert_called_once_with()
        self.spark.SetTmsComplete.assert_not_called()
        self.movie.Class.ClassDefaultObject.DownloadPatcherFiles.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_files_timeout_is_terminal(self):
        self.setup_files()
        self.tick()
        self.trial.startup.since -= 46
        self.tick()
        self.tick()
        self.assertEqual(self.trial.phase, "startup_timeout")
        self.trial.sdk.construct_object.assert_called_once_with(self.movie.Class, self.engine)
        self.movie.DownloadPatcherFiles.assert_called_once_with()
        self.spark.SetTmsComplete.assert_not_called()
        self.request.assert_not_called()

    def test_return_to_title_ui_without_tms_is_not_success(self):
        self.setup_files()
        self.tick()
        cb = self.file_callbacks()
        cb["GotoNextStartupStep"](self.movie, None, None, None)
        cb["PatcherDownloadProcessComplete"](self.movie, None, None, None)
        self.tick()
        self.assertEqual(self.trial.phase, "finished_without_tms")
        self.assertFalse(self.trial.sent)
        self.spark.SetTmsComplete.assert_not_called()
        self.request.assert_not_called()

    def test_files_stop_if_server_is_no_longer_empty(self):
        self.setup_files()
        self.engine.GamePlayers.append(object())
        self.tick()
        self.movie.DownloadPatcherFiles.assert_not_called()
        self.engine.GamePlayers.clear()
        self.tick()
        self.tick(free=False)
        self.assertEqual(self.trial.phase, "context_changed")
        self.request.assert_not_called()

    def test_files_only_on_an_unopened_instance(self):
        self.setup_files()
        self.trial.sdk.find_all.return_value = [Record(Name=SECRET)]
        self.tick()
        self.assertEqual(self.trial.phase, "title_screen_busy")
        self.trial.sdk.construct_object.assert_not_called()
        self.request.assert_not_called()

    def test_files_do_not_start_when_navigation_guard_fails(self):
        self.setup_files()
        self.hooks.has_hook.return_value = False
        self.tick()
        self.assertEqual(self.trial.phase, "startup_guard_unavailable")
        self.movie.DownloadPatcherFiles.assert_not_called()
        self.request.assert_not_called()

    def test_files_incompatible_modes(self):
        for options in ({}, dict(spark_menu=True, spark_only=True), dict(spark_private=True),
                        dict(spark_only=True, title_read=True), dict(inspect_offline=True)):
            with self.assertRaises(ValueError):
                runner.launch(None, False, startup_files=True, **options)

    def test_menu_rechecks_occupancy_and_waits_for_real_result(self):
        from experiments.windows import private_session as session
        self.setup_files()
        os.environ["BL2_SPARK_PROBE"] = "menu"
        probe = Record(spark_test=None, sdk=self.trial.sdk, create=False, log=lambda **v: self.rows.append(v))
        api = Record(CurrentGameState=0, GetGameSettings=Mock(return_value=None), CreateOnlineGame=Mock())
        player = Record(GetLoginStatus=lambda index: "LS_LoggedIn")
        self.world.Game.OnlineSub = Record(Sessions=[], PlayerInterface=player, GameInterface=api)
        self.world._path_name = lambda: "MenuMap.TheWorld"
        with patch.object(session, "SparkTrial", sp.SparkTrial, create=True):
            step = session.PrivateSession.menu_probe
            self.assertIs(step(probe, self.world, self.engine), False)
            self.assertIs(step(probe, self.world, self.engine), False)
            self.movie.DownloadPatcherFiles.assert_called_once_with()
            probe.next_files = 0
            self.world.Game.OnlineSub.Sessions.append(object())
            self.assertIsNone(step(probe, self.world, self.engine))
            self.assertEqual(probe.spark_test.phase, "context_changed")
            api.CreateOnlineGame.assert_not_called()
            self.request.assert_not_called()

    def test_one_call_and_no_invented_ack(self):
        self.tick()
        self.spark.IsSparkEnabled = lambda: True
        self.spark.SparkInitialization = object()
        self.tick()
        self.tick()
        self.assertEqual(self.trial.phase, "pending")
        self.assertIsNone(self.trial.outcome)
        callback = self.hooks.add_hook.call_args_list[0].args[-1]
        check = self.hooks.add_hook.call_args_list[1].args[-1]
        for _ in range(3):
            check(self.spark, Record(key=SECRET), Record(name="SP_Wait"), None)
        self.assertEqual(len([v for v in self.rows if v["action"] == "sp_step"]), 1)
        callback(object(), Record(Result=Record(name="Foreign")), None, None)
        self.assertIsNone(self.trial.outcome)
        callback(self.spark, Record(Result=Record(name="ExampleOutcome")), None, None)
        self.tick()
        self.assertEqual(self.trial.phase, "callback_observed")
        self.assertEqual(self.trial.outcome, "ExampleOutcome")
        self.request.assert_called_once_with(0, None, None, None)
        self.ack.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_readiness_and_vacancy(self):
        self.tick(False)
        self.tick(True, False)
        self.engine.GamePlayers.append(object())
        self.tick()
        self.engine.GamePlayers.clear()
        self.world.Game.NumPlayers = 1
        self.tick()
        self.world.Game.NumPlayers = 0
        self.world.NetMode = 2
        self.tick()
        self.world.NetMode = 1
        self.spark.SparkInitialization = object()
        self.tick()
        self.assertEqual(self.trial.phase, "busy_or_unknown")
        self.request.assert_not_called()

    def test_never_retry_on_type_error(self):
        self.request.side_effect = TypeError(SECRET)
        self.tick()
        self.tick()
        self.request.assert_called_once()
        self.assertEqual(self.trial.phase, "arguments_rejected")
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_reject_signature_drift(self):
        self.request.func._properties()[1].Name = "NotTheExpectedField"
        self.tick()
        self.assertEqual(self.trial.phase, "unverified_api")
        self.request.assert_not_called()

    def test_disallow_conflicting_modes(self):
        for options in ({}, dict(spark_menu=True), dict(spark_private=True), dict(inspect_offline=True)):
            with self.assertRaises(ValueError):
                runner.launch(None, False, title_read=True, **options)
        for options in ({}, dict(spark_only=True), dict(spark_private=True), dict(inspect_offline=True)):
            with self.assertRaises(ValueError):
                runner.launch(None, False, attended=True, **options)
        for kwargs in (dict(create=True), dict(create=False, inspect_offline=True)):
            with self.assertRaises(ValueError):
                runner.launch(None, spark_only=True, **kwargs)
        with self.assertRaises(ValueError):
            runner.launch(None, False, spark_only=True, spark_private=True)
        with self.assertRaises(ValueError):
            runner.launch(None, False, inspect_offline=True, spark_private=True)
        for kwargs in (dict(create=True), dict(create=False, inspect_offline=True),
                       dict(create=False, spark_only=True), dict(create=False, spark_private=True)):
            with self.assertRaises(ValueError):
                runner.launch(None, spark_menu=True, **kwargs)

    def test_activation_does_not_confirm_a_session(self):
        self.tick()
        self.spark.SparkInitialization = Record(bDone=False, RequestState=SECRET, UserStatus=SECRET)
        self.spark.IsSparkEnabled = lambda: True
        self.tick()
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.tick()
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.assertEqual(self.trial.phase, "pending")
        self.assertNotIn(SECRET, json.dumps(self.rows))
        self.trial.outcome = "Example_Failure"
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.tick(free=False)
        self.assertEqual(self.trial.phase, "context_changed")
        self.assertFalse(self.trial.private_probe_allowed(self.engine))

    def test_only_two_verified_completions_allow_a_private_probe(self):
        self.tick()
        def boolean(key, result):
            return Mock(func=declaration(key, [prop("ReturnValue", "BoolProperty", 128 | 1280)]),
                        return_value=result)
        busy = boolean("IsInitializing", False)
        done = boolean("IsInitialized", True)
        self.spark.IsTmsComplete = boolean("IsTmsComplete", True)
        self.spark.GetLoginStatus = Mock(func=declaration("GetLoginStatus", [
            prop("ReturnValue", "ByteProperty", 128 | 1280)]), return_value=Record(name="LS_LoggedIn"))
        self.spark.SparkInitialization = Record(IsInitialized=done, IsInitializing=busy,
                                                 IsDisabled=boolean("IsDisabled", False))
        self.spark.IsSparkEnabled = lambda: True
        self.tick()
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        busy.return_value = True
        self.tick()
        busy.return_value = False
        self.tick()
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.tick()
        self.assertEqual(self.trial.phase, "initialized")
        self.assertTrue(self.trial.private_probe_allowed(self.engine))
        self.assertIsNone(self.trial.outcome)
        self.spark.IsTmsComplete.return_value = False
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.spark.IsTmsComplete.return_value = True
        done.return_value = False
        self.assertFalse(self.trial.private_probe_allowed(self.engine))
        self.request.assert_called_once()

    def test_unknown_getter_signatures_never_invoked(self):
        wrong = Mock(func=declaration("IsInitialized", [prop("Input", "BoolProperty")]))
        login = Mock(func=declaration("GetLoginStatus", [prop("Unknown", "ByteProperty"),
                     prop("ReturnValue", "ByteProperty", 128 | 1280)]))
        self.spark.SparkInitialization = Record(IsInitialized=wrong, FailureStep=SECRET)
        self.spark.GetLoginStatus = login
        health = sp.sp_health(self.spark)
        self.assertNotIn(SECRET, json.dumps(health))
        self.assertFalse(sp.sp_complete(health))
        wrong.assert_not_called()
        login.assert_not_called()

    def test_only_known_steps_are_recorded(self):
        self.assertEqual(sp.sp_step_name("Check For TMS"), "CheckForTMS")
        self.assertEqual(sp.sp_step_name("HTTP_INIT"), "HttpInit")
        self.assertEqual(sp.sp_step_name(SECRET + "_CheckForTMS"), "contains_TMS")
        self.assertEqual(sp.sp_step_name(SECRET), "other")
        self.assertIsNone(sp.sp_step_name(object()))

    def test_timeline_distinguishes_false_zero_and_unknown(self):
        self.hooks.Type.PRE = 0
        rows = []
        sp.sp_timeline(Record(hooks=self.hooks), lambda **v: rows.append(v), lambda: self.spark)
        obj = self.spark.SparkInitialization = Record(CurrentStep=-1, Waiting=False, StepConfiguration=[SECRET])
        desc = declaration("GearboxFramework.SparkInitializationProcess:StartProcess",
                           [prop("ReturnValue", "BoolProperty", 128 | 1280)])
        self.assertEqual(len(rows[0]["installed"]), 14)
        cb = self.hooks.add_hook.call_args_list[3].args[-1]
        for value in (False, 0, None, False):
            self.assertIsNone(cb(obj, Record(unsafe=SECRET), value, Record(func=desc)))
        self.assertEqual([r["boolean"] for r in rows[1:]], [False, None, None, False])
        self.assertEqual([r["byte"] for r in rows[1:]], [None, 0, None, None])
        self.assertTrue(all(r["same"] and r["expected"] for r in rows[1:]))
        self.assertEqual(rows[-1]["ordinal"], 4)
        self.assertNotIn(SECRET, json.dumps(rows))

    def test_title_matching_is_private_and_passive(self):
        self.hooks.Type.PRE = 0
        rows = []
        sp.sp_title_trace(Record(hooks=self.hooks), lambda **v: rows.append(v))
        installed = {v.args[2]: v.args[3] for v in self.hooks.add_hook.call_args_list}
        self.assertEqual(len(installed), 16)
        name = installed["bl2_title_GetDownloadPatcherFileName_post"]
        add = installed["bl2_title_AddFileToDownload_pre"]
        self.assertIsNone(name(None, None, SECRET, Record(func=declaration("GetDownloadPatcherFileName"))))
        fn = declaration("AddFileToDownload", [prop("ControllerId", "ByteProperty"), prop("File", "StrProperty")])
        self.assertIsNone(add(Record(Files=[]), Record(ControllerId=0, File=SECRET), None, Record(func=fn)))
        self.assertTrue(rows[-1]["matches_native"] and rows[-1]["primary"])
        self.assertNotIn(SECRET, json.dumps(rows))

    def test_title_download_is_not_an_initialization_notification(self):
        base = "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:"
        string = prop("File", "StrProperty")
        status = Mock(func=declaration(base + "GetTitleFileState",
                      [string, prop("ReturnValue", "ByteProperty", 128 | 1280)]))
        status.return_value = Record(name="OERS_NotStarted")
        request = Mock(func=declaration(base + "ReadTitleFile", [prop("ControllerId", "ByteProperty"),
                       string, prop("ReturnValue", "BoolProperty", 128 | 1280)]), return_value=True)
        provider = Record(GetTitleFileState=status, ReadTitleFile=request)
        spark = Record(GetDownloadPatcherFileName=Mock(func=declaration(
            "GearboxFramework.SparkInterfaceImpl:GetDownloadPatcherFileName",
            [prop("ReturnValue", "StrProperty", 128 | 1280)]), return_value=SECRET),
            IsTmsComplete=Mock(return_value=False), SetTmsComplete=Mock())
        probe = sp.TitleRead(lambda **v: self.rows.append(v))
        self.assertEqual(probe.poll(spark, provider), "waiting")
        status.return_value.name = "OERS_Done"
        self.assertEqual(probe.poll(spark, provider), "waiting")
        spark.IsTmsComplete.return_value = True
        self.assertEqual(probe.poll(spark, provider), "ready")
        request.assert_called_once_with(0, SECRET)
        spark.SetTmsComplete.assert_not_called()
        self.assertNotIn(SECRET, json.dumps(self.rows))

        # Reproduce the dedicated server's synchronous negative return.
        spark.IsTmsComplete.return_value = False
        status.return_value.name = "OERS_Failed"
        request.reset_mock()
        request.return_value = False
        failed = sp.TitleRead(lambda **v: self.rows.append(v))
        self.assertEqual(failed.poll(spark, provider), "title_not_accepted")
        request.assert_called_once_with(0, SECRET)
        spark.SetTmsComplete.assert_not_called()
        spark.GetDownloadPatcherFileName.return_value = "../" + SECRET
        rejected = sp.TitleRead(lambda **v: self.rows.append(v))
        self.assertEqual(rejected.poll(spark, provider), "invalid_title")
        request.assert_called_once()
        self.assertNotIn(SECRET, json.dumps(self.rows))

    def test_menu_probe_is_opt_in_single_and_does_not_create(self):
        from experiments.windows import private_session as session
        probe = Record(spark_test=None, sdk=Record(hooks=self.hooks), create=False,
                       log=lambda **v: self.rows.append(v))
        api = Record(CurrentGameState=0, GetGameSettings=Mock(return_value=None), CreateOnlineGame=Mock())
        player = Record(GetLoginStatus=lambda index: "LS_LoggedIn")
        self.world.Game.OnlineSub = Record(Sessions=[], PlayerInterface=player, GameInterface=api)
        self.world._path_name = lambda: "MenuMap.TheWorld"
        with patch.object(session, "SparkTrial", sp.SparkTrial, create=True), patch.dict(os.environ, {}, clear=True):
            session.PrivateSession.menu_probe(probe, self.world, self.engine)
            self.assertIsNone(probe.spark_test)
            os.environ["BL2_SPARK_PROBE"] = "menu"
            for change in (dict(create=True), dict(create=False)):
                probe.create = change["create"]
                session.PrivateSession.menu_probe(probe, self.world, self.engine)
                if probe.create:
                    self.assertIsNone(probe.spark_test)
            session.PrivateSession.menu_probe(probe, self.world, self.engine)
            self.request.assert_called_once_with(0, None, None, None)
            self.assertEqual(probe.spark_test.phase, "pending")
            api.CreateOnlineGame.assert_not_called()


class IsolatedInspectTests(unittest.TestCase):
    def setUp(self):
        home = Path(r"C:\Users\BL2Test")
        self.enterContext(patch.object(runner.Path, "home", return_value=home))
        self.cloud = self.enterContext(patch.object(runner.base, "cloud_disabled", return_value=True))
        self.slots = self.enterContext(patch.object(runner.base, "no_local_slots", return_value=True))
        self.state = dict(admin=False, desktop=True, private_lab=True, steam=True, steam_pid=7,
                          docs=str(home / "Documents"), servers=[], beacon=[], game=[])

    def test_offline_profile_before_and_after_launch(self):
        runner.isolated_check(self.state, 7, None, None, None)
        self.cloud.assert_called_once_with(runner.GAME, self.state, reuse=True)
        self.slots.assert_called_once_with(self.state)
        running = self.state | dict(servers=[20], game=[20])
        runner.isolated_check(running, 7, 20, None, None)
        for change in (dict(admin=True), dict(private_lab=False), dict(desktop=False),
                       dict(steam=False), dict(steam_pid=8), dict(docs="elsewhere"),
                       dict(servers=[20, 21]), dict(beacon=[20]), dict(game=[21])):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "environment"):
                runner.isolated_check(running | change, 7, 20, None, None)

    def test_offline_inspection_excludes_online_exceptions_and_local_saves(self):
        for pins, config in ((("x", "y"), None), (None, "z")):
            with self.assertRaisesRegex(ValueError, "environment"):
                runner.isolated_check(self.state, 7, None, pins, config)
        for check in (self.cloud, self.slots):
            check.return_value = False
            with self.assertRaisesRegex(ValueError, "environment"):
                runner.isolated_check(self.state, 7, None, None, None)
            check.return_value = True

    def test_inspect_offline_rejects_online_create_start_and_invite_before_snapshot(self):
        with (patch.object(runner, "snapshot") as online, patch.object(runner.base, "snapshot") as offline,
              patch.object(runner.subprocess, "Popen") as process):
            for create, env in ((True, {}), (False, {"BL2_PRIVATE_START": "1"}),
                                (False, {"BL2_INVITE_FRIEND": SECRET})):
                with patch.dict(os.environ, env, clear=True), self.assertRaisesRegex(ValueError, "^environment$"):
                    runner.launch(Mock(), create, inspect_offline=True)
            online.assert_not_called()
            offline.assert_not_called()
            process.assert_not_called()
