"""Exercise the actual exported sensor, without Steam or network access."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import sys
import os

from experiments.windows import compose, lab_windows as lab, private_profile as profile
from experiments.windows.export_server import export_server
from test_lab_windows import synthetic, INI


class PrivateProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        target = cls.root / "server"
        export_server(target)
        cls.files = {profile.MAIN: compose.observer(target, *compose.project(synthetic()), "empty"),
                     lab.CONFIG: compose.engine_ini(INI, "empty")}
        cls.plan = dict(profile="empty", args=list(compose.ARGS), app=49520, build=9218157,
                        level=50, mode=2, missions=287, stations=73, environment={})

    def test_four_slot_map_can_only_be_observed(self):
        fixed = {profile.MAIN: compose.observer(self.root / "server", *compose.project(synthetic()), "caverns4"),
                 lab.CONFIG: compose.engine_ini(INI, "caverns4")}
        plan = dict(self.plan, profile="caverns4", args=compose.arguments("caverns4"))
        with self.assertRaises(ValueError):
            profile.prepare(fixed, plan, create=True, preflight=True)
        with self.assertRaises(ValueError):
            profile.prepare(self.files, self.plan, preflight=True)
        files, args = profile.prepare(fixed, plan, preflight=True)
        self.assertTrue(args[1].startswith("Caverns_P?dedicated=true?bIsLanMatch=false?MaxPlayers=4"))
        self.assertIn("bShouldAdvertise=false?NumPublicConnections=0", args[1])
        self.assertEqual(files[profile.MAIN].count(b"bIsLanMatch=false?MaxPlayers=4"), 3)
        self.assertIn(b"if FIXED_TRAVEL.ready(world,engine):", files[profile.MAIN])
        sdk = SimpleNamespace(hooks=SimpleNamespace(Type=SimpleNamespace(PRE=0, POST=1), add_hook=Mock()),
                              find_all=lambda cls: [])
        context = {"__name__": "__main__", "__file__": str(self.root / "__main__.py")}
        with patch.dict(sys.modules, unrealsdk=sdk), patch.dict(os.environ, {}, clear=True):
            exec(files[profile.MAIN], context)
        self.assertFalse(context["LAN"].create)
        self.assertEqual(context["FIXED_TRAVEL"].capacity, 4)
        with self.assertRaises(ValueError):
            context["PrivateSession"](sdk, "Caverns_P", self.root / "test.jsonl", create=True)

    def test_explicit_private_request_and_passive_default(self):
        for create in (False, True):
            with self.subTest(create=create):
                files, args = profile.prepare(self.files, self.plan, create=True) if create else profile.prepare(self.files, self.plan)
                self.assertIn("bShouldAdvertise=false", args[1])
                self.assertIn("NumPublicConnections=0", args[1])
                self.assertIn(profile.PRIVATE_OPTIONS.encode(), files[lab.CONFIG])
                self.assertEqual(files[lab.CONFIG].count(b"-Suppress=DevOnlineGame"), int(create))
                self.assertNotIn(b"-Suppress=DevOnline", self.files[lab.CONFIG])
                self.assertEqual(files[profile.MAIN].count(profile.PRIVATE_OPTIONS.encode()), 3)
                hooks = SimpleNamespace(Type=SimpleNamespace(PRE=0, POST=1), add_hook=Mock())
                sdk = SimpleNamespace(hooks=hooks, find_all=lambda cls: [])
                context = {"__name__": "__main__", "__file__": str(self.root / "__main__.py")}
                with patch.dict(sys.modules, unrealsdk=sdk), patch.dict(os.environ, {}, clear=True):
                    exec(files[profile.MAIN], context)
                session = context["LAN"]
                self.assertEqual(type(session).__name__, "PrivateSession")
                self.assertIs(session.create, create)
                self.assertIsNone(context["GUEST_TRAVEL"])
                self.assertEqual(context["PLAY_PROBE"] is not None, create)
                self.assertFalse(session.attempted)
                self.assertIn(compose.OPTIONS.encode(), self.files[lab.CONFIG])
                self.assertIn(profile.LAN_BINDING.encode(), self.files[profile.MAIN])

    def test_remote_motion_and_native_shots(self):
        source = profile.prepare(self.files, self.plan, create=True)[0][profile.MAIN]
        self.assertNotIn(b"mode.FireType=", source)
        self.assertNotIn(b"world.Game.SetStartGameTimer(", source)
        obj = SimpleNamespace
        engine = obj(GamePlayers=[])
        hooks = obj(Type=obj(PRE=0, POST=1, POST_UNCONDITIONAL=2), add_hook=Mock(return_value=True))
        sdk = obj(hooks=hooks, find_all=lambda cls: [], find_object=lambda *a: engine)
        ctx = {"__name__": "__main__", "__file__": str(self.root / "__main__.py")}
        with patch.dict(sys.modules, unrealsdk=sdk), patch.dict(os.environ, {}, clear=True):
            exec(source, ctx)
        probe = ctx["PLAY_PROBE"]
        self.assertFalse(probe.instant)
        probe.log = Mock()
        probe.watch.guest_counts["ApplyInventorySaveGameData"] = 1
        pri = obj(ExpLevel=80, bSaveGameLoaded=True)
        gri = obj(PRIArray=[pri], StartGameState=4)
        game = obj(Class=obj(Name="WillowCoopGameInfo"), GameReplicationInfo=gri, NumPlayers=1,
                   MaxPlayers=1, StartGameState=4)
        world = obj(Game=game, GRI=gri, PreparingLevelNames=[], NetMode=1, TimeSeconds=4,
                    _path_name=lambda: "Interlude_P.WorldInfo")
        pri.Owner = pc = obj(WorldInfo=world, PlayerReplicationInfo=pri, bDeleteMe=False,
                             Class=obj(Name="WillowPlayerController"), GetExpLevelLoadedFromSavedGame=lambda: 80)
        gun = obj(WorldInfo=world, bDeleteMe=False, _path_name=lambda: "gun")
        pc.Pawn = pawn = obj(Controller=pc, WorldInfo=world, GetExpLevel=lambda: 80,
                             Location=obj(X=30,Y=40,Z=0), _path_name=lambda: "pawn", Weapon=gun,
                             Class=obj(Name="WillowPlayerPawn"), bDeleteMe=False)
        seed = obj(verified=True, recheck=None)
        probe.poll(world, engine, seed)
        self.assertTrue(probe.origin.ready)
        self.assertFalse(probe.log.call_args.kwargs["class_match"])
        self.assertIsNone(probe.origin.owner(gun))
        pc.CharacterClass = obj(Name="CharClass_Mechromancer")
        self.assertIsNotNone(probe.origin.owner(gun))
        pawn.Location.X += 320
        world.TimeSeconds += 2
        probe.poll(world, engine, seed)
        self.assertEqual(probe.log.call_args.kwargs["pawn_movement"], 320)
        self.assertTrue(probe.log.call_args.kwargs["class_match"])
        self.assertNotIn("Location", str(probe.log.call_args))
        pawn._path_name = lambda: "pawn2"
        probe.poll(world, engine, seed)
        self.assertIsNone(probe.log.call_args.kwargs["pawn_movement"])
        hit = probe.after("WillowWeapon", "ProcessInstantHitBullet")
        args = obj(Impact=obj(HitActor=object(), HitLocation=obj(X=360,Y=40,Z=0)))
        hit(gun, args, None, None)
        self.assertEqual(probe.log.call_args.kwargs["impact_from_pawn"], 10)
        pri.ExpLevel = 50
        self.assertIsNone(probe.origin.owner(gun))
        hit(gun, args, None, None)
        self.assertEqual(probe.counts["ProcessInstantHitBullet"], 1)

    def test_missing_gate_or_unknown_destination_is_rejected(self):
        for marker in (compose.OPTIONS, profile.LAN_BINDING, "before=True, compatibility=True"):
            bad = self.files | {profile.MAIN: self.files[profile.MAIN].replace(marker.encode(), b"", 1)}
            with self.assertRaises(ValueError):
                profile.prepare(bad, self.plan)
        with self.assertRaises(ValueError):
            profile.prepare(self.files, self.plan | {"profile": "round50"})
        with self.assertRaises(ValueError):
            profile.prepare(self.files, self.plan, create=1)
