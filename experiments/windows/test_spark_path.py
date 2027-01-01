"""Synthetic Spark declarations and VM guards. Never launch Steam or the game."""
import json
import os
from pathlib import Path
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import run_private as runner, spark_path as sp


SECRET = "PRIVATE_VALUE"


def declaration(path, fields=()):
    return Record(Name=path.rpartition(":")[2], _path_name=lambda: path,
                  _properties=lambda: fields, DefaultValue=SECRET)


def prop(name, kind, flags=128, **extra):
    return Record(Name=name, Class=Record(Name=kind), PropertyFlags=flags,
                  DefaultValue=SECRET, **extra)


class SparkPathTests(unittest.TestCase):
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
