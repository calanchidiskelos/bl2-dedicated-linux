"""Synthetic PC records and a fake SDK. No live Steam, network, or game."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from experiments.windows import compose, lab_windows as lab
from experiments.windows.export_server import export_server
import test_reference

INI = (b"Map=MenuMap.umap\r\nLocalMap=MenuMap.umap\r\n;LocalOptions=?listen\r\n"
       b"[Core.System]\r\nbMuteAudioWhenNotInFocus=TRUE\r\n"
       b"[IpDrv.TcpNetDriver]\r\nInitialConnectTimeout=60.0\r\nConnectionTimeout=30.0\r\n")


def synthetic(level=50, count=73, last=b"Sanctuary"):
    case = test_reference.CompletedSeedTests
    case.setUpClass()
    names = [b"Sanctuary", b"Interlude"] + [str(i).encode("ascii") for i in range(count-2)]
    stations = test_reference.VisitedStationsTests.record(names, last)
    data = case().record(extra=stations + case.field(1, b"private-player"))
    return case.field(2, level) + data[len(case.field(2, 50)):]


class NativeProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        private = tempfile.TemporaryDirectory()
        cls.addClassCleanup(private.cleanup)
        cls.root = Path(private.name).resolve()
        cls.server = cls.root / "server"
        export_server(cls.server)

    def test_reference_projection_and_unsupported_saves(self):
        seed, stations = compose.project(synthetic())
        self.assertEqual((len(seed["missions"]), seed["mode"], seed["active"], len(stations)), (287, 2, None, 73))
        self.assertNotIn("private-player", repr(seed))
        for bad in (synthetic(51), synthetic(count=72), synthetic(last=b"Interlude"), b"broken"):
            with self.assertRaises(ValueError):
                compose.project(bad)

    def test_invalid_archive_or_save_cannot_be_staged(self):
        invalid = self.root / "Save0003.sav"
        invalid.write_bytes(b"0" * 1234)
        with self.assertRaises(ValueError):
            compose.reference(invalid)
        with self.assertRaises(ValueError):
            lab.sdk_subset(invalid)
        self.assertEqual(invalid.read_bytes(), b"0" * 1234)

    def test_expected_steam_game_and_maps(self):
        game = self.root / "steamapps/common/Borderlands 2"
        paths = [lab.CONFIG, lab.WIN / "Borderlands2.exe", lab.WIN / "steam_api.dll"]
        paths.extend(Path("WillowGame/CookedPCConsole") / (name + ".upk") for name in lab.MAPS)
        for relative in paths:
            (game / relative).parent.mkdir(parents=True, exist_ok=True)
            (game / relative).write_bytes(b"fixture")
        manifest = game.parent.parent / "appmanifest_49520.acf"
        manifest.write_bytes(b'"appid" "49520"\n"buildid" "9218157"\n')
        with self.assertRaises(ValueError):
            lab.verify_game(game)
        with patch.object(lab, "EXE_SHA", hashlib.sha256(b"fixture").hexdigest()):
            self.assertEqual(lab.verify_game(game), b"fixture")
            manifest.write_bytes(b'"appid" "49520"\n"buildid" "999"\n')
            with self.assertRaises(ValueError):
                lab.verify_game(game)
            manifest.write_bytes(b'"appid" "49520"\n"buildid" "9218157"\n')
            (game / paths[-1]).write_bytes(b"")
            with self.assertRaises(ValueError):
                lab.verify_game(game)

    def test_only_guest_profile_extends_timeouts(self):
        for profile in compose.PROFILES:
            data = compose.engine_ini(INI, profile)
            self.assertEqual(data.count(b"Map=MenuMap.umap"), 2)
            count = 4 if profile == "caverns4" else 1
            self.assertIn(f"LocalOptions=?dedicated=true?bIsLanMatch=true?MaxPlayers={count}".encode(), data)
            self.assertIn(b"bMuteAudioWhenNotInFocus=FALSE", data)
            self.assertEqual(data.count(b"=120.0"), 2 if profile == "round50" else 0)
            self.assertEqual(b"-Suppress=DevNet" in data, profile == "round50")
            with self.assertRaises(ValueError):
                compose.engine_ini(data, profile)
        with self.assertRaises(ValueError):
            compose.engine_ini(INI.replace(b"60.0", b"70.0"), "round50")

    @unittest.skipUnless(sys.platform == "win32", "Windows path validation")
    def test_network_destination_rejected_before_io(self):
        with self.assertRaises(ValueError):
            lab.local_disk(Path(r"\\example.invalid\test\trial"))

    def test_both_observers_can_initialise_with_a_stub(self):
        for profile in compose.PROFILES:
            with self.subTest(profile=profile):
                guest = profile == "round50"
                output = self.root / profile
                output.mkdir()
                program = compose.observer(self.server, *compose.project(synthetic()), profile)
                self.assertNotIn(b"private-player", program)
                api = SimpleNamespace(Type=SimpleNamespace(PRE=0, POST=1), add_hook=Mock())
                env = {k: "1" for k in compose.RESUME} if guest else {}
                context = {"__name__": "__main__", "__file__": str(output / "__main__.py")}
                with patch.dict(sys.modules, unrealsdk=SimpleNamespace(hooks=api)), patch.dict(os.environ, env, clear=True):
                    exec(program, context)
                rows = [json.loads(row) for row in (output / "world.jsonl").read_text().splitlines()]
                self.assertEqual([row["event"] for row in rows], ["init", "ready"])
                self.assertTrue(api.add_hook.called)
                fixed = profile in ("caverns", "caverns4")
                target = "Caverns_P" if fixed else "Interlude_P"
                self.assertEqual(context["TRAVEL_TARGET"], target)
                self.assertEqual(context["WORLD_SEED"].target, target.lower())
                self.assertEqual(compose.arguments(profile)[1], target + compose.options(profile))
                if profile == "caverns4":
                    self.assertEqual(program.count(b"MaxPlayers=4"), 3)
                    self.assertNotIn(b"MaxPlayers=1", program)
                    self.assertIn(b"NumPublicConnections=4,NumPrivateConnections=0", program)
                    self.assertEqual(context["FIXED_TRAVEL"].capacity, 4)
                self.assertEqual("FIXED_TRAVEL" in context, fixed)
                if fixed:
                    self.assertIn(b"world.ServerTravel('Caverns_P?", program)
                    self.assertNotIn(b"world.ServerTravel('Interlude_P?", program)
                    self.assertIn(b"if FIXED_TRAVEL.ready(world,engine):\n            LAN.observe", program)
                    self.assertIn("Interlude", context["LOADER_TRIAL"].stations)
                self.assertTrue(context["LOADER_TRIAL"].complete)
                self.assertEqual(len(context["LOADER_TRIAL"].stations), 73)
                self.assertEqual(context["LAN"].campaign_level, 50)
                self.assertFalse(context["INIT_WATCH"].listen)
                if guest:
                    travel = context["GUEST_TRAVEL"]
                    self.assertTrue(travel.round_trip and travel.recover_dust and travel.early_return)
                    self.assertTrue(travel.native_rejoin and travel.selection_recovery and travel.cleanup)
                    self.assertIn("NotifyClosedSaveGameChannel", context["GT_EXTRA_EXIT"])
                    self.assertTrue(context["PLAY_PROBE"].instant and context["PLAY_PROBE"].tracking)
                    self.assertIsNotNone(context["PLAY_PROBE"].origin)
                    self.assertIsNotNone(context["DIALOG_WATCH"])
                    self.assertIsNotNone(context["AI_WATCH"])
                else:
                    self.assertIsNone(context["GUEST_TRAVEL"])
                    self.assertIsNone(context["PLAY_PROBE"])

    def test_native_observers_refresh_once_before_travel_and_never_at_announcement(self):
        for profile in ("empty", "round50"):
            with self.subTest(profile=profile):
                output = self.root / ("dlc-" + profile)
                output.mkdir()
                program = compose.observer(self.server, *compose.project(synthetic()), profile)
                hooks = SimpleNamespace(Type=SimpleNamespace(PRE=0, POST=1), add_hook=Mock())
                manager = SimpleNamespace(
                    Name="Manager_0", Class=SimpleNamespace(Name="WillowDownloadableContentManager"),
                    AllContent=[], InstalledContent=[], RejectedContent=[], RefreshDLC=Mock(return_value=True),
                    bDlcEnumOutstanding=False, bDlcOfferEnumOutstanding=False, bCanInstallCompatibilityContent=False)
                engine = SimpleNamespace(GamePlayers=[], DLCManager=manager, DLCEnumerator=SimpleNamespace())
                interface = SimpleNamespace(GetGameSettings=Mock(return_value=None), CreateOnlineGame=Mock(return_value=True))
                game = SimpleNamespace(NumPlayers=0, MaxPlayers=1, GameInterface=interface)
                world = SimpleNamespace(_path_name=lambda: "MenuMap.TheWorld", Game=game, NetMode=1, TimeSeconds=4,
                                        PreparingLevelNames=[], StreamingLevels=[object()], ServerTravel=Mock())
                settings = SimpleNamespace(Name="Match_1", Class=SimpleNamespace(Name="WillowOnlineGameSettings"))
                sdk = SimpleNamespace(hooks=hooks, find_object=lambda *args: engine,
                                      find_class=Mock(), construct_object=Mock(return_value=settings))
                context = {"__name__": "__main__", "__file__": str(output / "__main__.py")}
                env = {k: "1" for k in compose.RESUME} if profile == "round50" else {}
                with patch.dict(sys.modules, unrealsdk=sdk), patch.dict(os.environ, env, clear=True):
                    exec(program, context)

                # Drive the actual assembled sensor, isolating unrelated campaign probes.
                for name in ("INIT_WATCH", "WORLD_COMPARE", "LOADER_TRIAL", "GUEST_TRAVEL"):
                    if context[name] is not None:
                        context[name].poll = Mock()
                context["MAP_START"].register = Mock()
                clock = SimpleNamespace(monotonic=Mock())
                context["time"] = clock
                origin = int(context["TRACE"].start) + 1

                def tick(seconds):
                    clock.monotonic.return_value = origin + seconds
                    context["sample"](SimpleNamespace(WorldInfo=world), "Engine.GameInfo:Tick")

                for target, key, value in ((world, "_path_name", lambda: "Loader.TheWorld"),
                                           (world, "NetMode", 2), (game, "NumPlayers", 1), (game, "MaxPlayers", 2),
                                           (engine, "GamePlayers", [object()]), (manager, "AllContent", [1]),
                                           (manager, "bDlcEnumOutstanding", True),
                                           (manager, "bDlcOfferEnumOutstanding", True)):
                    with patch.object(target, key, value):
                        tick(1)
                manager.RefreshDLC.assert_not_called()
                tick(2)
                tick(3)
                manager.RefreshDLC.assert_called_once_with(True, False)
                self.assertTrue(all(type(arg) is bool for arg in manager.RefreshDLC.call_args.args))
                manager.InstalledContent = list(range(36))
                manager.bCanInstallCompatibilityContent = True
                manager.bDlcOfferEnumInstallPending = True
                with patch.object(manager, "bDlcEnumOutstanding", True):
                    tick(7)
                tick(10)
                tick(15.999)
                world.ServerTravel.assert_not_called()
                tick(16)
                tick(17)
                world.ServerTravel.assert_called_once_with("Loader" + compose.OPTIONS, True, False)

                lan = context["LAN"]
                self.assertFalse(lan.refresh)
                world._path_name = lambda: "Interlude_P.TheWorld"
                manager.bDlcOfferEnumInstallPending = False
                with patch.object(lan, "configure_campaign"):
                    for seconds in (4, 12, 16):
                        world.TimeSeconds = seconds
                        lan.observe(world, engine)
                interface.CreateOnlineGame.assert_called_once_with(0, "Game", settings)
                manager.RefreshDLC.assert_called_once_with(True, False)

    def test_empty_observes_completed_guest_missions_without_play_probe(self):
        output = self.root / "guest-missions"
        output.mkdir()
        seed, stations = compose.project(synthetic())
        program = compose.observer(self.server, seed, stations, "empty")
        hooks = SimpleNamespace(Type=SimpleNamespace(PRE=0, POST=1), add_hook=Mock())
        sdk = SimpleNamespace(hooks=hooks, find_all=lambda cls: [])
        context = {"__name__": "__main__", "__file__": str(output / "__main__.py")}
        with patch.dict(sys.modules, unrealsdk=sdk), patch.dict(os.environ, {}, clear=True):
            exec(program, context)
        self.assertIsNone(context["PLAY_PROBE"])
        self.assertIsNone(context["GUEST_TRAVEL"])
        self.assertTrue({"PlayProbe", "gp_timer", "ShotOrigin", "ThrowProbe"}.isdisjoint(context))
        hooks.add_hook.reset_mock()

        # Exercise the actual assembled MissionTrack, including both empty
        # journal checks before a single remote character finishes loading.
        journal = [SimpleNamespace(MissionDef=SimpleNamespace(_path_name=lambda name=m["name"]: name))
                   for m in seed["missions"]]
        tracker = SimpleNamespace(MissionList=journal, bDataValidated=True, ActiveMission=None,
                                  GetMissionStatus=lambda mission: 4, GetActiveMission=lambda: None,
                                  SetActiveMission=Mock())
        gri = SimpleNamespace(StartGameState=2, GetCurrPlaythrough=lambda: 2, MissionTracker=tracker, PRIArray=[])
        game = SimpleNamespace(Class=SimpleNamespace(Name="WillowCoopGameInfo"), StartGameState=2,
                               GameReplicationInfo=gri, NumPlayers=0, MaxPlayers=1, SetStartGameTimer=Mock())
        world = SimpleNamespace(_path_name=lambda: "Interlude_P.TheWorld", Game=game, GRI=gri, NetMode=1,
                                PreparingLevelNames=[], StreamingLevels=[object()], TimeSeconds=30)
        engine = SimpleNamespace(GamePlayers=[], DLCManager=SimpleNamespace(InstalledContent=range(36),
                                                                           RejectedContent=[]))
        monitor, flow = context["MISSION_TRACK"], context["JOIN_FLOW"]
        flow.done = True
        monitor.seed.verified = monitor.seed.accepted = True
        monitor.seed.stage = "retained"
        monitor.poll(world, engine, flow)
        world.TimeSeconds += 4
        monitor.poll(world, engine, flow)
        self.assertTrue(monitor.ready)

        game.NumPlayers = 1
        game.StartGameState = gri.StartGameState = 4
        pc = SimpleNamespace(Class=SimpleNamespace(Name="WillowPlayerController"), WorldInfo=world, bDeleteMe=False)
        pc.Pawn = SimpleNamespace(Controller=pc, WorldInfo=world, bDeleteMe=False)
        pc.PlayerReplicationInfo = SimpleNamespace(Owner=pc, ExpLevel=50, bSaveGameLoaded=True)
        gri.PRIArray.append(pc.PlayerReplicationInfo)
        monitor.watch.guest_counts.update(ClientValidateMissionData=1, ApplyInventorySaveGameData=1)
        with patch.object(pc.PlayerReplicationInfo, "ExpLevel", 51):
            monitor.poll(world, engine, flow)
            self.assertFalse(monitor.entered)
        monitor.poll(world, engine, flow)
        self.assertTrue(monitor.entered)
        world.TimeSeconds += 2
        monitor.poll(world, engine, flow)
        monitor.finish(world, engine)
        rows = [json.loads(line) for line in monitor.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["phase"] for r in rows if "phase" in r], ["entry", "before_logout"])
        self.assertFalse(any("error" in row for row in rows))
        hooks.add_hook.assert_not_called()
        tracker.SetActiveMission.assert_not_called()
        game.SetStartGameTimer.assert_not_called()

    def test_guest_reader_rejects_missing_ambiguous_or_changed_definition(self):
        reader = compose._guest_reader((self.server / "play_probe.py").read_text(encoding="utf-8"))
        for invalid in ("", reader * 2, "@unexpected\n" + reader,
                        reader.replace("return pc", "return pc.Unexpected()")):
            with self.assertRaises(ValueError):
                compose._guest_reader(invalid)

    def test_native_command_starts_with_server_and_omits_launcher_switch(self):
        original = (self.server / "options.py").read_text(encoding="utf-8")
        args = ["Launcher.exe", "-NoLauncher", "server", compose.TARGET + compose.OPTIONS]
        args[0] = "/sample/" + args[0]
        with patch.object(sys, "argv", args), patch.dict(os.environ, SteamGameId="49520"):
            exec(original, {})
        self.assertEqual(args[1], "-NoLauncher")
        self.assertEqual(compose.ARGS[:2], ("server", "Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1"))
        self.assertNotIn("-NoLauncher", compose.ARGS)
        self.assertEqual(tuple(args[2:]), compose.ARGS)

    def test_stages_once_without_private_input_files(self):
        parent = self.root / "scratch"
        parent.mkdir()
        game, save = parent / "Steam/steamapps/common/BL2", parent / "input/Save0003.sav"
        files = {lab.CONFIG: INI, Path("sdk_mods/__main__.py"): b"# synthetic"}
        target = parent / "temporary trial"
        lab.stage(target, game, save, files, {"profile": "empty"})
        self.assertEqual((target / "overlay" / lab.CONFIG).read_bytes(), INI)
        self.assertFalse(list(target.rglob("*.sav")))
        self.assertEqual(json.loads((target / "plan.json").read_text()), {"profile": "empty"})
        for folder in (game, save.parent, parent / "SaveData", parent / "My Games"):
            folder.mkdir(parents=True, exist_ok=True)
            with self.assertRaises(ValueError):
                lab.stage(folder / "bad", game, save, files, {})
        with self.assertRaises(ValueError):
            lab.stage(target, game, save, {}, {})
        self.assertEqual((target / "overlay" / lab.CONFIG).read_bytes(), INI)


if __name__ == "__main__":
    unittest.main()
