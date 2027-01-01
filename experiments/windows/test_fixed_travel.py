"""Replay Caverns admission and map requests with the concatenated sensor."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

from guest_travel import GT_GUARDS


def owner(name, parent=None):
    cls = Obj(Name=name, Class=Obj(Name="Class"), ClassDefaultObject=Obj(),
              _path_name=lambda: "WillowGame." + name)
    cls._inherits = lambda other: cls is other or parent is other
    return cls


def declaration(cls, method, params=None):
    fields = [Obj(Name=name, PropertyFlags=128) for name in
              (GT_GUARDS[method] if params is None else params)]
    return Obj(Name=method, Outer=cls, _path_name=lambda: cls._path_name() + ":" + method,
               _properties=lambda: iter(fields))


class FixedTravelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).with_name("fixed_travel.py")
        helpers = source.parents[2] / "init_watch.py"
        namespace = {}
        exec(helpers.read_text(encoding="utf-8") + "\n" + source.read_text(encoding="utf-8"), namespace)
        cls.guard = namespace["FixedTravel"]
        if namespace["_FIXED_GUARDS"] != GT_GUARDS:
            raise AssertionError("Windows and portable travel signatures differ")

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "fixed.jsonl"
        self.pc = owner("WillowPlayerController")
        self.base = owner("WillowGameInfo")
        self.coop = owner("WillowCoopGameInfo", self.base)
        self.game = Obj(Class=self.coop, NumPlayers=0, MaxPlayers=1, ServerTravel=Mock())
        self.world = Obj(_path_name=lambda: "Caverns_P.TheWorld:PersistentLevel.WorldInfo_0",
                         NetMode=1, Game=self.game, GRI=Obj(PRIArray=[]), bStartup=False,
                         bBegunPlay=True, PreparingLevelNames=[], CommittedPersistentLevel=None)
        self.engine = Obj(GamePlayers=[])
        self.fns, self.callbacks = [], {}
        for method in GT_GUARDS:
            pc = method == "ServerTeleportPlayerToStation"
            fn = declaration(self.pc if pc else self.base, method)
            self.fns.append(fn)
            setattr(self.pc.ClassDefaultObject if pc else self.game, method, Mock(_func=None, func=fn))

        def add(route, phase, tag, callback):
            key = route, phase, tag
            if key in self.callbacks:
                return False
            self.callbacks[key] = callback
            return True

        classes = {cls._path_name(): cls for cls in (self.base, self.pc, self.coop, owner("Unrelated"))}
        self.hooks = Obj(Type=Obj(PRE=0), Block=object(), add_hook=Mock(side_effect=add),
                         has_hook=lambda *key: key in self.callbacks)
        self.sdk = Obj(find_class=classes.__getitem__, find_all=Mock(return_value=self.fns), hooks=self.hooks)
        self.fixed = self.guard(self.sdk, self.path)

    def rows(self):
        return [json.loads(line) for line in self.path.read_text(encoding="ascii").splitlines()]

    def ready(self):
        return self.fixed.ready(self.world, self.engine)

    def test_load_and_unrelated_maps_are_untouched(self):
        for package in ("MenuMap", "Loader", "Interlude_P", "Caverns_P_Other"):
            with patch.object(self.world, "_path_name", return_value=package + ".TheWorld"):
                self.assertFalse(self.ready())
        for obj, key, value in ((self.world, "bStartup", True), (self.world, "bBegunPlay", False),
                                (self.world, "NetMode", 2), (self.game, "MaxPlayers", 2),
                                (self.engine, "GamePlayers", [object()]),
                                (self.world, "PreparingLevelNames", ["Loader"])):
            with patch.object(obj, key, value):
                self.assertFalse(self.ready())
        self.hooks.add_hook.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertTrue(self.ready())

    def test_all_six_block_without_touching_guest_or_changing_maps(self):
        start = time.monotonic()
        self.assertTrue(self.ready())
        self.game.NumPlayers = 1
        self.assertTrue(self.ready())
        self.sdk.find_all.assert_called_once_with("Core.Function")
        self.assertEqual(len(self.callbacks), 6)
        for callback in self.callbacks.values():
            self.assertIs(callback("PRIVATE", "PRIVATE", "PRIVATE", "PRIVATE"), self.hooks.Block)
        self.game.ServerTravel.assert_not_called()
        registered, *blocks = self.rows()
        self.assertEqual(registered, dict(event="registered", guards=6, hooks=6, wall=registered["wall"],
                                          routes=sorted(k[0] for k in self.callbacks)))
        self.assertLessEqual(start, registered["wall"])
        self.assertCountEqual([row["method"] for row in blocks], GT_GUARDS)
        self.assertTrue(all(row["event"] == "blocked" and row["wall"] >= registered["wall"] for row in blocks))
        self.assertNotIn("PRIVATE", self.path.read_text())

    def test_subclass_and_state_overrides_exclude_unrelated_and_exit_methods(self):
        state = Obj(Class=Obj(Name="State"), Outer=self.pc,
                    _path_name=lambda: self.pc._path_name() + ":PlayerWalking")
        extra = [declaration(self.coop, "InitiateTravel"),
                 declaration(state, "ServerTeleportPlayerToStation")]
        self.fns.extend(extra + [declaration(owner("Unrelated"), "InitiateTravel"),
                                 declaration(self.pc, "ClientTravel", ()),
                                 declaration(self.base, "CheckMapChangeConditions", ())])
        self.assertTrue(self.ready())
        self.assertEqual(len(self.callbacks), 8)
        self.assertEqual(self.rows()[0]["hooks"], 8)
        for fn in extra:
            self.assertIn(fn._path_name(), [key[0] for key in self.callbacks])

    def test_active_travel_can_be_inherited_from_a_framework(self):
        fn = self.game.DoTravelTheWorld.func
        fn._path_name = lambda: "Engine.GameInfo:DoTravelTheWorld"
        self.assertTrue(self.ready())
        self.assertIn(fn._path_name(), self.rows()[0]["routes"])

    def test_four_slot_guards_survive_changes_in_occupancy(self):
        fixed = self.guard(self.sdk, self.path, capacity=4)
        self.assertFalse(fixed.ready(self.world, self.engine))
        self.game.MaxPlayers = 4
        for n in (0, 1, 2, 3, 4, 3, 0):
            self.game.NumPlayers = n
            self.assertTrue(fixed.ready(self.world, self.engine))
            self.assertEqual(len(self.callbacks), 6)
            for callback in self.callbacks.values():
                self.assertIs(callback(None, None, None, None), self.hooks.Block)
        self.assertEqual(len(self.rows()), 43)
        self.game.ServerTravel.assert_not_called()

    def test_unknown_signatures_stop_before_registration(self):
        self.fns.append(declaration(self.coop, "InitiateTravel", ("PRIVATE",)))
        self.assertFalse(self.ready())
        self.assertFalse(self.ready())
        self.assertFalse(self.callbacks)
        self.assertEqual([row["event"] for row in self.rows()], ["failed"])
        self.assertNotIn("PRIVATE", self.path.read_text())

    def test_first_registration_requires_vacant_server(self):
        self.world.GRI.PRIArray.append(object())
        self.assertFalse(self.ready())
        self.assertEqual(self.rows()[0]["reason"], "occupied")
        self.assertFalse(self.callbacks)

    def test_collision_prevents_advertisement_and_preserves_partial_guards(self):
        add = self.hooks.add_hook.side_effect
        self.hooks.add_hook.side_effect = lambda *args: False if self.callbacks else add(*args)
        self.assertFalse(self.ready())
        self.assertFalse(self.ready())
        self.assertEqual(self.rows()[0]["event"], "failed")
        callback, = self.callbacks.values()
        self.assertIs(callback(None, None, None, None), self.hooks.Block)

    def test_failed_log_cannot_allow_travel(self):
        self.assertTrue(self.ready())
        callback = next(iter(self.callbacks.values()))
        with patch.object(self.fixed, "_emit", side_effect=OSError("PRIVATE")):
            self.assertIs(callback(None, None, None, None), self.hooks.Block)
        self.assertFalse(self.ready())
        self.assertNotIn("PRIVATE", self.path.read_text())

    def test_lost_hook_and_bounded_log(self):
        self.assertTrue(self.ready())
        callback = next(iter(self.callbacks.values()))
        for _ in range(150):
            self.assertIs(callback(None, None, None, None), self.hooks.Block)
        self.callbacks.popitem()
        self.assertFalse(self.ready())
        self.assertEqual(len(self.rows()), 128)
        self.assertEqual(self.rows()[-1]["event"], "failed")
