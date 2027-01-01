"""Synthetic reflection only. No game, VM or SDK installation."""
import json
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import surface_scan as scan


def declaration(path, fields=(), parent=None):
    return Record(_path_name=lambda: path, _inherits=lambda base: base == parent or base == path,
                  FunctionFlags=0x2000, NumParams=len(fields), _properties=lambda: fields)


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.game = Record(NumPlayers=0, MaxPlayers=4, OnlineSub=Record(Sessions=[]))
        self.world = Record(NetMode=1, Game=self.game, GRI=Record(PRIArray=[]),
                            _path_name=lambda: "Caverns_P.TheWorld")
        self.engine = Record(GamePlayers=[], GameViewport=None, Client=None)
        self.classes = [declaration("WinDrv.CustomClient", parent="Engine.Client"),
                        declaration("Engine.RenderTargetExample"), declaration("UserMods.Viewport")]
        self.functions = []
        self.default = Record(Name="Default__Client", Class=Record(ClassDefaultObject=None))
        self.live = Record(Name="PRIVATE_SAMPLE", Class=Record(ClassDefaultObject=None))
        def find(kind, exact=True):
            if kind == "Core.Class":
                return self.classes
            if kind == "Core.Function":
                return self.functions
            self.assertFalse(exact)
            return [self.default, self.live] if kind == "Engine.Client" else []
        self.sdk = Record(find_class=lambda name: name, find_all=Mock(side_effect=find))

    def scan(self):
        return scan.sp_surface_scan(self.sdk, self.world, self.engine)

    def test_return_and_out_types_find_unnamed_factories(self):
        returned = Record(PropertyFlags=0x580, Class=Record(Name="ObjectProperty"),
                          PropertyClass=self.classes[0])
        out = Record(PropertyFlags=0x180, Class=Record(Name="ClassProperty"), MetaClass=self.classes[1])
        self.functions = [declaration("WillowGame.Service:Build", (returned, out)),
                          declaration("Engine.Helper:MakeWindowless"),
                          declaration("WinDrv.Display:Produce", (Record(PropertyFlags=0x80),))]
        self.engine.Client = self.live
        result = self.scan()
        self.assertEqual(result["errors"], 0)
        self.assertEqual(result["classes"], ["WinDrv.CustomClient", "Engine.RenderTargetExample"])
        self.assertEqual(result["surface"], [dict(method="Engine.Helper:MakeWindowless", static=True)])
        self.assertEqual([x["direction"] for x in result["objects"]], ["return", "out"])
        self.assertEqual([x["target"] for x in result["objects"]], result["classes"])
        self.assertTrue(result["client"])
        self.assertFalse(result["viewport"])
        self.assertEqual(result["instances"]["Engine.Client"], 1)
        self.assertNotIn("PRIVATE_SAMPLE", json.dumps(result))

    def test_conditions_fail_before_scanning(self):
        for owner, key, value in ((self.world, "NetMode", 2), (self.game, "NumPlayers", 1),
                                  (self.game, "MaxPlayers", 1), (self.world.GRI, "PRIArray", [1]),
                                  (self.game.OnlineSub, "Sessions", [1]), (self.engine, "GamePlayers", [1]),
                                  (self.world, "_path_name", lambda: "Loader.TheWorld")):
            with patch.object(owner, key, value):
                self.assertIsNone(self.scan())
        self.sdk.find_all.assert_not_called()
        self.world._path_name = lambda: "MenuMap.TheWorld"
        self.assertEqual(self.scan()["world"], "menumap")

    def test_skip_private_classes_and_opaque_structs(self):
        class Opaque:
            Class = Record(Name="StructProperty")
            PropertyFlags = 0x580
            def __getattr__(self, _name):
                raise AssertionError("Unexpected value or struct access")
        self.functions = [declaration("Engine.Client:Probe", (Opaque(),)),
                          declaration("UserMods.View:MakeViewport"),
                          declaration("Engine.View:GetViewportToken"),
                          declaration("Engine.View:ReadViewport.Private")]
        result = self.scan()
        self.assertEqual(result["errors"], 0)
        self.assertEqual(result["objects"], [])
        self.assertEqual(result["surface"], [])

    def test_error_budget_and_time_limit(self):
        self.functions = [None] + [declaration("Engine.Display:Viewport" + str(i)) for i in range(400)]
        result = self.scan()
        self.assertEqual(result["errors"], 1)
        self.assertGreater(result["truncated"], 0)
        self.assertLessEqual(len(json.dumps(result).encode()), 18000)
        with patch.object(scan._sf_time, "monotonic", side_effect=[0, 4, 4, 4]):
            self.assertTrue(self.scan()["limited"])
