"""Synthetic private session API. No game, credentials, network or invitations."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from discovery import LAN_CAMPAIGN_IDS
from experiments.windows import private_session as session


class PrivateSessionTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.path = Path(private.name) / "private_session.jsonl"
        self.api = Record(GetGameSettings=Mock(return_value=None), GetGameState=Mock(return_value=0),
                          CreateOnlineGame=Mock(return_value=True), SendGameInviteToFriend=Mock())
        self.api.SendGameInviteToFriend._func = Record(_properties=lambda: [
            Record(Name=n, PropertyFlags=128) for n in ("LocalUserNum", "Friend", "PRIVATE_VALUE")])
        self.player = Record(GetLoginStatus=Mock(return_value=Record(name="LS_LoggedIn")),
                             IsLoggedIn=Mock(return_value=True))
        tracker = Record(bDataValidated=True, MissionList=range(287), GetActiveMission=lambda: None)
        gri = Record(MissionTracker=tracker, PRIArray=[], GetCurrPlaythrough=lambda: 2, StartGameState=2)
        self.game = Record(NumPlayers=0, MaxPlayers=1, Class=Record(Name="WillowCoopGameInfo"),
                           GameReplicationInfo=gri, StartGameState=2, GameInterface=self.api,
                           OnlineSub=Record(PlayerInterface=self.player, GameInterface=self.api),
                           PlayerReplicationInfoClass=Record(ClassDefaultObject=Record(SessionName="Game")))
        self.world = Record(Game=self.game, GRI=gri, TimeSeconds=12, NetMode=1, StreamingLevels=[1],
                            PreparingLevelNames=[], _path_name=lambda: "Interlude_P.TheWorld")
        self.engine = Record(GamePlayers=[], DLCManager=Record(
            InstalledContent=range(36), RejectedContent=[], bDlcEnumOutstanding=False,
            bDlcOfferEnumOutstanding=False, bDlcOfferEnumInstallPending=False,
            HasCompatibilityData=lambda: True, NeedsCompatibilityPack=lambda: False))
        self.seed = Record(complete=True, target="interlude_p", verified=True, accepted=True,
                           stage="retained", recheck=None)
        self.context = dict(WORLD_SEED=self.seed, JOIN_FLOW=Record(mode="selection", done=True, closed=False),
                            MISSION_TRACK=Record(complete=True, ready=True, ended=False),
                            LOADER_TRIAL=Record(complete=True, phase="retained", failed=False))
        self.enterContext(patch.dict(vars(session), self.context))
        ids = LAN_CAMPAIGN_IDS
        props = {key: 0 for key in ids.values()}
        self.obj = Record(
            Class=Record(Name="WillowOnlineGameSettings"), Name="PRIVATE_VALUE",
            bIsLanMatch=True, bIsDedicated=False, bShouldAdvertise=True, bAllowInvites=False, bUsesPresence=True,
            bAllowJoinViaPresence=True, bAllowJoinInProgress=False, NumPublicConnections=4,
            NumPrivateConnections=0, NumOpenPublicConnections=0, NumOpenPrivateConnections=0,
            PropertyMappings=[Record(Name=k, Id=v, MappingType=0) for k, v in ids.items()],
            Properties=[Record(PropertyId=v, AdvertisementType=2, Data=Record(Type=1)) for v in ids.values()],
            GetPlaythrough=lambda obj: props[ids["PlayThrough"]], GetExpLevel=lambda obj: props[ids["HostExpLevel"]],
            HasProperty=lambda key: key in props, SetIntProperty=Mock(side_effect=props.__setitem__))
        self.sdk = Record(find_all=lambda cls: [], find_class=Mock(return_value=object()),
                          construct_object=Mock(return_value=self.obj))

    def probe(self, **kwargs):
        return session.PrivateSession(self.sdk, "Interlude_P", self.path, campaign_level=50, **kwargs)

    def tick(self, probe, t):
        self.world.TimeSeconds = t
        probe.observe(self.world, self.engine)

    def rows(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def tearDown(self):
        self.api.SendGameInviteToFriend.assert_not_called()
        if self.path.is_file():
            self.assertNotIn("PRIVATE_VALUE", self.path.read_text(encoding="utf-8"))

    def test_spark_menu_waits_for_two_empty_checks_after_travel(self):
        probe = self.probe()
        probe.spark_test = Record(sent=True, tick=Mock())
        self.api.CurrentGameState = 0
        del self.api.GetGameState
        self.game.OnlineSub.Sessions = []
        with patch.dict(session.os.environ, {"BL2_SPARK_PROBE": "menu"}, clear=True):
            self.seed.complete = False
            for now in (66, 69, 75):
                self.tick(probe, now)
            self.seed.complete = True
            self.tick(probe, 80)
            probe.spark_test.tick.assert_not_called()
            self.tick(probe, 84)
        probe.spark_test.tick.assert_called_once_with(self.world, self.engine, approved=True, free=True)
        self.api.CreateOnlineGame.assert_not_called()

    def test_passive_by_default_and_no_identifiers(self):
        probe = self.probe()
        self.tick(probe, 12)
        self.tick(probe, 15)
        sample = self.rows()[-1]
        self.assertTrue(sample["logged_in"] and sample["eligible"] and sample["create_available"])
        self.assertEqual(self.rows()[0]["invite_methods"]["game.SendGameInviteToFriend"], ["LocalUserNum", "Friend", "other"])
        self.assertEqual(sample["status"], "absent")
        self.assertFalse(sample["confirmed"])
        self.api.CreateOnlineGame.assert_not_called()
        self.sdk.construct_object.assert_not_called()
        for kwargs in (dict(create=1), dict(create="yes"), dict(refresh=True), dict(via_loader=True)):
            with self.assertRaises(ValueError):
                self.probe(**kwargs)

    def test_spark_initializer_declaration_only(self):
        method = Mock()
        method._func = Record(_properties=lambda: [
            Record(PropertyFlags=128, Name="PRIVATE_VALUE"), Record(PropertyFlags=128 | 1024)])
        self.engine.SparkInterface = Record(StartSparkInitialization=method, SparkInitialization=None)
        measured = session._spark_status(self.engine)
        self.assertTrue(measured["init_available"])
        self.assertEqual(measured["init_parameters"], 1)
        self.assertNotIn("PRIVATE_VALUE", repr(measured))
        method.assert_not_called()

    def test_assembled_source_uses_existing_discovery(self):
        source = Path(session.__file__)
        code = (source.parents[2] / "discovery.py").read_text(encoding="utf-8")
        context = dict(self.context, jf_empty=session.jf_empty, jf_matches=session.jf_matches)
        exec(code + "\n" + source.read_text(encoding="utf-8"), context)
        probe = context["PrivateSession"](self.sdk, "Interlude_P", self.path, campaign_level=50)
        self.tick(probe, 12)
        self.assertTrue(self.rows()[-1]["eligible"])
        self.assertIsInstance(probe, context["LanSession"])
        self.api.CreateOnlineGame.assert_not_called()

    def test_only_one_private_request_then_two_asynchronous_readbacks(self):
        probe = self.probe(create=True)
        self.tick(probe, 9)
        self.api.CreateOnlineGame.assert_not_called()
        self.tick(probe, 12)
        self.assertEqual(self.rows()[-1], {"action": "returned", "accepted": True})
        self.api.CreateOnlineGame.assert_called_once_with(0, "Game", self.obj)
        self.assertFalse(self.obj.bIsLanMatch or self.obj.bShouldAdvertise or self.obj.bAllowJoinViaPresence)
        self.assertTrue(self.obj.bAllowInvites and self.obj.bIsDedicated)
        self.assertTrue(self.obj.bUsesPresence)
        self.assertEqual((self.obj.NumPublicConnections, self.obj.NumPrivateConnections), (0, 1))
        self.assertFalse(probe.confirmed)
        self.tick(probe, 15)
        self.api.GetGameSettings.return_value = self.obj
        self.api.GetGameState.return_value = Record(name="OGS_Pending")
        self.obj.NumOpenPrivateConnections = 1
        self.tick(probe, 18)
        self.tick(probe, 19)
        self.assertFalse(probe.confirmed)
        self.tick(probe, 21)
        self.assertFalse(probe.confirmed)
        self.api.GetGameState.return_value = Record(name="OGS_InProgress")
        self.tick(probe, 24)
        self.assertFalse(probe.confirmed)
        self.tick(probe, 27)
        self.assertTrue(probe.confirmed)
        self.obj.bShouldAdvertise = True
        self.tick(probe, 30)
        self.assertFalse(probe.confirmed or self.rows()[-1]["verified"])
        self.api.CreateOnlineGame.assert_called_once()

    def test_occupied_world_wrong_mode_or_unverified_campaign_block_create(self):
        for obj, key, value in ((self.world, "NetMode", 2), (self.world, "_path_name", lambda: "Loader.TheWorld"),
                                (self.game, "NumPlayers", 1), (self.engine, "GamePlayers", [1]),
                                (self.game, "StartGameState", 0), (self.seed, "verified", False),
                                (self.engine.DLCManager, "bDlcEnumOutstanding", True),
                                (self.context["MISSION_TRACK"], "ready", False),
                                (self.context["JOIN_FLOW"], "closed", True)):
            with self.subTest(key=key), patch.object(obj, key, value):
                self.tick(self.probe(create=True), 12)
                self.sdk.construct_object.assert_not_called()
                self.api.CreateOnlineGame.assert_not_called()

    def test_local_unconfirmed_or_conflicting_login_block_create(self):
        for status, logged in ((Record(name="LS_UsingLocalProfile"), True), (2, None),
                               (None, None), ("LS_LoggedIn", False), ("PRIVATE_VALUE", None)):
            self.player.GetLoginStatus.return_value = status
            self.player.IsLoggedIn.return_value = logged
            self.tick(self.probe(create=True), 12)
            self.assertIsNot(self.rows()[-1]["logged_in"], True)
            self.sdk.construct_object.assert_not_called()
        self.api.CreateOnlineGame.assert_not_called()

    def test_unavailable_or_existing_session_is_never_replaced(self):
        for current, state, status in ((self.obj, 0, "active"), (None, 1, "absent"), (None, None, "absent")):
            self.api.GetGameSettings.return_value = current
            self.api.GetGameState.return_value = state
            self.tick(self.probe(create=True), 12)
            self.assertEqual(self.rows()[-1]["status"], status)
        self.api.GetGameSettings.side_effect = ValueError("PRIVATE_VALUE")
        self.tick(self.probe(create=True), 12)
        self.assertEqual(self.rows()[-1]["status"], "unavailable")
        self.sdk.construct_object.assert_not_called()
        self.api.CreateOnlineGame.assert_not_called()

    def test_changed_preconditions_during_construction_abort(self):
        self.api.GetGameSettings.side_effect = [None, self.obj]
        self.tick(self.probe(create=True), 12)
        self.assertEqual(self.rows()[-1], {"action": "failed", "stage": "readback"})
        self.api.GetGameSettings.side_effect = None
        for value in (1, None, False):
            with patch.object(self.obj, "NumOpenPublicConnections", value):
                self.tick(self.probe(create=True), 12)
                self.assertEqual(self.rows()[-1], {"action": "failed", "stage": "readback"})
        del self.obj.bAllowInvites
        self.tick(self.probe(create=True), 12)
        self.assertEqual(self.rows()[-1], {"action": "failed", "stage": "setting_bAllowInvites"})
        self.api.CreateOnlineGame.assert_not_called()

    def test_settings_only_interface_requires_two_separate_reads_and_recheck(self):
        del self.api.GetGameState
        self.game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName = None
        probe = self.probe(create=True)
        self.tick(probe, 12)
        self.api.CreateOnlineGame.assert_not_called()
        self.assertEqual(self.rows()[-1]["status"], "no_settings")
        self.tick(probe, 15)
        self.api.CreateOnlineGame.assert_called_once_with(0, "Game", self.obj)
        self.assertEqual(self.api.GetGameSettings.call_count, 3)
        self.api.GetGameSettings.return_value = self.obj
        self.tick(probe, 18)
        self.tick(probe, 21)
        self.assertFalse(probe.confirmed)

    def test_session_state_getter_and_errors(self):
        self.api.GetGameSessionState = Mock(side_effect=RuntimeError())
        probe = self.probe(create=True)
        self.tick(probe, 12)
        self.tick(probe, 15)
        self.api.CreateOnlineGame.assert_not_called()
        self.api.GetGameSessionState.side_effect = None
        self.api.GetGameSessionState.return_value = Record(name="OGS_NoSession")
        self.tick(probe, 18)
        self.api.CreateOnlineGame.assert_called_once()

    def test_cached_zero_is_not_a_confirmed_session(self):
        del self.api.GetGameState
        probe = self.probe(create=True)
        self.tick(probe, 12)
        self.tick(probe, 15)
        self.api.GetGameSettings.return_value = self.obj
        self.obj.GameState = 0
        self.obj.NumOpenPrivateConnections = 1
        self.tick(probe, 18)
        self.assertFalse(self.rows()[-1]["private_slot"])
        self.tick(probe, 21)
        self.assertEqual(self.rows()[-1]["action"], "transport")
        self.assertFalse(self.rows()[-2]["private_slot"])
        self.assertFalse(probe.confirmed)
        self.api.StartOnlineGame = Mock()
        with patch.dict(session.os.environ, BL2_PRIVATE_START="1", BL2_INVITE_FRIEND=""):
            for t in (24, 27, 30, 33):
                self.tick(probe, t)
        self.api.StartOnlineGame.assert_not_called()
        self.api.GetGameState = Mock(return_value=0)
        self.tick(probe, 36)
        self.assertFalse(self.rows()[-1]["private_slot"])

    def test_completion_is_bound_to_session_and_sender(self):
        callbacks = {}
        self.sdk.hooks = Record(Type=Record(POST=1), has_hook=lambda *args: True,
            add_hook=lambda path, kind, uid, fn: callbacks.update({uid.split(".")[-1]: fn}))
        for action in ("Create", "Start"):
            name = "On" + action + "OnlineGameComplete"
            setattr(self.api, name, Record(_path_name=lambda n=name: "IpDrv.OnlineGameInterfaceImpl:" + n,
                _properties=lambda: [Record(Name=n, Class=Record(Name=k + "Property"), PropertyFlags=128)
                                     for n, k in (("SessionName", "Name"), ("bWasSuccessful", "Bool"))]))
        def finish(kind, ok=True, owner=None, key="Game"):
            callbacks[kind](owner or self.api, Record(SessionName=key, bWasSuccessful=ok), None, None)
            return True
        self.api.StartOnlineGame = Mock(side_effect=lambda k: finish("start"))
        with patch.dict(session.os.environ, BL2_PRIVATE_START="1", BL2_INVITE_FRIEND=""):
            probe = self.probe(create=True)
            self.tick(probe, 12)
            self.api.GetGameSettings.return_value = self.obj
            self.api.GetGameState.return_value = 1
            self.obj.NumOpenPrivateConnections = 1
            finish("create", owner=object())
            finish("create", key="PRIVATE_VALUE")
            for t in (15, 18, 21, 24):
                self.tick(probe, t)
            self.api.StartOnlineGame.assert_not_called()
            finish("create")
            for t in (27, 30, 33, 36):
                self.tick(probe, t)
            self.api.StartOnlineGame.assert_called_once_with("Game")
            self.assertFalse(probe.confirmed)
            self.api.GetGameState.return_value = 3
            for t in (39, 42):
                self.tick(probe, t)
            self.assertTrue(probe.confirmed)
            finish("start", False)
            self.tick(probe, 45)
            self.assertFalse(probe.confirmed)
            self.assertEqual(probe.results, {"start": False, "create": True})

    def test_rejected_start_cannot_be_confirmed_or_repeated(self):
        self.api.StartOnlineGame = Mock(return_value=False)
        with patch.dict(session.os.environ, BL2_PRIVATE_START="1", BL2_INVITE_FRIEND=""):
            probe = self.probe(create=True)
            self.tick(probe, 12)
            self.api.GetGameSettings.return_value = self.obj
            self.api.GetGameState.return_value = 1
            self.obj.NumOpenPrivateConnections = 1
            for t in range(15, 48, 3):
                self.tick(probe, t)
            self.api.GetGameState.return_value = 3
            self.tick(probe, 48)
            self.tick(probe, 51)
            self.assertFalse(probe.confirmed)
            self.api.StartOnlineGame.assert_called_once()

    def test_transport_returns_only_verdict(self):
        self.assertIsNone(session._private_transport(self.api, "Game"))
        for value, expected in (((True, "PRIVATE_VALUE"), True), ((True, ""), False),
                                ((False, "PRIVATE_VALUE"), False), ((1, "PRIVATE_VALUE"), None)):
            self.api.GetResolvedConnectString = Mock(return_value=value)
            self.assertIs(session._private_transport(self.api, "Game"), expected)

    def test_empty_delegate_list_is_not_a_completion(self):
        ready = session._completion_ready
        info = dict(create_listeners=0, start_listeners=0, sessions=1, linked=True, named=True, linked_state=1)
        for action, state in (("create", 1), ("start", 3)):
            info["linked_state"] = state
            self.assertTrue(ready(action, {action}, {}, info, state, state, state))
            for changes in (dict(linked=False), dict(named=False), dict(sessions=0), dict(linked_state=0),
                            {action + "_listeners": 1}, {action + "_listeners": None}):
                self.assertFalse(ready(action, {action}, {}, info | changes, state, state, state))
            self.assertFalse(ready(action, {action}, {}, info, state, 0, state))
            self.assertFalse(ready(action, {action}, {action: False}, info, state, state, state))
            self.assertFalse(ready(action, {action}, {}, info | {"linked_state": 0}, 0, 0, 0))

    def test_spark_is_observed_only(self):
        self.engine.GetSparkInterface = Mock()
        self.assertFalse(session._spark_status(self.engine)["instance"])
        self.engine.GetSparkInterface.assert_not_called()
        self.engine.SparkInterface = Record(IsShiftEnabled=lambda: False, IsSparkEnabled=lambda: True,
            RestartSparkInitialization=Mock(), StartSparkInitialization=Mock(), WithShift="PRIVATE_VALUE")
        status = session._spark_status(self.engine)
        self.assertFalse(status["IsShiftEnabled"])
        self.assertTrue(status["IsSparkEnabled"])
        self.assertNotIn("WithShift", status)
        self.engine.SparkInterface.RestartSparkInitialization.assert_not_called()
        self.engine.SparkInterface.StartSparkInitialization.assert_not_called()

    def test_local_record_and_unrelated_names_do_not_imply_started(self):
        self.api.ServerSessionName = "PRIVATE_VALUE"
        self.obj.GameState = 0
        self.game.OnlineSub.Sessions = [Record(SessionName="Game", GameSettings=self.obj)]
        probe = self.probe()
        self.api.GetGameSettings.return_value = self.obj
        self.tick(probe, 12)
        info = self.rows()[-1]["indicators"]
        self.assertTrue(info["named"] and info["linked"])
        self.assertFalse(info["name_match"])
        self.assertEqual(info["linked_state"], 0)
        self.assertFalse(probe.confirmed)

    def test_interface_current_state_precedes_template_and_detects_conflicts(self):
        self.api.CurrentGameState = 1
        self.api.GetGameSettings.return_value = self.obj
        self.obj.GameState = 0
        self.assertEqual(session._private_session_state(self.api, "Game")[:2], ("conflicting", None))
        del self.api.GetGameState
        self.assertEqual(session._private_session_state(self.api, "Game")[:2], ("active", 1))
        self.api.GetGameSettings.return_value = None
        self.assertEqual(session._private_session_state(self.api, "Game")[:2], ("unavailable", None))
        self.api.CurrentGameState = 0
        self.assertEqual(session._private_session_state(self.api, "Game")[:2], ("no_settings", None))

    def test_start_requires_stable_private_slot_and_no_recipient(self):
        for enabled, recipient, expected in (("", "", 0), ("1", "TEST", 0), ("1", "", 1)):
            self.api.GetGameSettings.return_value = None
            self.api.GetGameState.return_value = 0
            self.api.StartOnlineGame = Mock(return_value=True)
            probe = self.probe(create=True)
            with patch.dict(session.os.environ, BL2_PRIVATE_START=enabled, BL2_INVITE_FRIEND=recipient):
                self.tick(probe, 12)
                self.api.GetGameSettings.return_value = self.obj
                self.api.GetGameState.return_value = 1
                self.obj.NumOpenPrivateConnections = 1
                for t in (15, 18, 21):
                    self.tick(probe, t)
                self.api.StartOnlineGame.assert_not_called()
                for t in (24, 27, 30):
                    self.tick(probe, t)
                self.assertEqual(self.api.StartOnlineGame.call_count, expected)

    def test_failed_or_rejected_requests_are_not_retried(self):
        for effect in (None, RuntimeError("PRIVATE_VALUE")):
            self.api.CreateOnlineGame.reset_mock()
            self.api.CreateOnlineGame.side_effect = effect
            self.api.CreateOnlineGame.return_value = False
            probe = self.probe(create=True)
            for t in (12, 15, 18):
                self.tick(probe, t)
            self.api.CreateOnlineGame.assert_called_once()
            self.assertFalse(probe.confirmed)
            self.assertIsNone(probe.requested)
