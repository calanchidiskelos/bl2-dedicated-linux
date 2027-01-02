"""Synthetic, synchronous observations only. No game or Steam access."""
import json
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import spark_decision as decision


_PRIVATE = "PRIVATE_VALUE"
_INIT = "GearboxFramework.SparkInitializationProcess:InitWithController"
_START = "GearboxFramework.SparkInitializationProcess:StartProcess"
_LOGIN = "OnlineSubsystemSteamworks.SparkInterfaceSteamworks:GetLoginStatus"
_LOCAL = "Engine.Engine:GetLocalPlayer"
_TMS = "GearboxFramework.SparkInterfaceImpl:IsTmsComplete"


def declaration(path, kind="BoolProperty"):
    prop = Record(Class=Record(Name=kind), PropertyFlags=128 | 1280, Name=_PRIVATE)
    return Record(Name=path.partition(":")[2], _path_name=lambda: path, _properties=lambda: [prop])


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.active, self.rows = {}, []
        self.fail = None

        def add(path, phase, label, callback):
            if (path, phase) == self.fail:
                raise RuntimeError(_PRIVATE)
            self.active[path, phase] = callback
            return True

        hooks = Record(Type=Record(PRE=0, POST=1), add_hook=add,
                       has_hook=lambda path, phase, label: (path, phase) in self.active,
                       remove_hook=lambda path, phase, label: self.active.pop((path, phase)) is not None)
        functions = [declaration(_LOGIN, "ByteProperty"), declaration(_LOCAL, "ObjectProperty"),
                     declaration(_TMS), declaration("Engine.Engine:GetPrimaryLocalPlayer", "StrProperty"),
                     declaration(_PRIVATE + ":GetLoginStatus"), declaration("Engine.Engine:" + _PRIVATE)]
        self.sdk = Record(hooks=hooks, find_all=Mock(return_value=functions), unreal=Record(UObject=Record))
        self.bound = Mock()

    def start(self):
        self.trace = decision.SparkDecision(self.sdk, lambda **v: self.rows.append(v))

    def emit(self, path, phase, result=None):
        if path in (_INIT, _START):
            self.assertIsNone(self.trace.observe(path.split(":")[1], ("pre", "post")[phase], result))
            return
        self.assertIsNone(self.active[path, phase](Record(Name=_PRIVATE), Record(data=_PRIVATE), result, self.bound))

    def tearDown(self):
        self.trace.close()
        self.assertEqual(self.active, {})
        self.assertNotIn(_PRIVATE, json.dumps(self.rows))
        self.bound.assert_not_called()
        self.assertEqual(sum(r["action"] == "sp_decision_summary" for r in self.rows), 1)

    def test_only_calls_inside_chain_are_logged_and_all_hooks_removed(self):
        self.start()
        self.emit(_TMS, 1, True)
        self.emit(_INIT, 0)
        self.emit(_LOGIN, 1, Record(name="LS_LoggedIn"))
        self.emit(_START, 0)
        self.emit(_LOCAL, 1, Record(Name=_PRIVATE))
        self.emit(_TMS, 1, False)
        self.emit(_START, 1, False)
        self.emit(_INIT, 1, _PRIVATE)
        self.emit(_LOGIN, 1, Record(name="LS_NotLoggedIn"))
        self.assertFalse(self.rows)
        self.trace.close()
        checks = [r for r in self.rows if r.get("stage") == "check"]
        self.assertEqual([r["in_start"] for r in checks], [False, True, True])
        self.assertTrue(checks[0]["logged_in"])
        self.assertTrue(checks[1]["present"])
        self.assertIs(checks[2]["boolean"], False)
        self.assertIs(self.rows[-3]["boolean"], False)
        summary = self.rows[-1]
        self.assertEqual(summary["registered"], summary["removed"])
        self.assertCountEqual(summary["monitored"], [_LOGIN, _TMS, _LOCAL])
        self.assertEqual((summary["checks"], summary["unfinished"], summary["gaps"]), (3, 0, 0))

    def test_unknown_results_are_not_boolean_and_missing_post_is_reported(self):
        self.start()
        self.emit(_START, 0)
        self.emit(_LOCAL, 1, _PRIVATE)
        self.emit(_TMS, 1, 0)
        self.emit(_LOGIN, 1, Record(name=_PRIVATE))
        self.trace.close()
        for row in self.rows[1:-1]:
            self.assertFalse({"logged_in", "present", "boolean"} & row.keys())
        self.assertEqual(self.rows[-1]["checks"], 3)
        self.assertEqual(self.rows[-1]["unfinished"], 1)

    def test_failed_optional_predicate_does_not_leave_live_observers(self):
        self.fail = (_TMS, 1)
        self.start()
        self.trace.close()
        self.assertEqual(len(self.rows), 1)
        self.assertNotIn(_TMS, self.rows[0]["monitored"])
        self.assertEqual(self.rows[0]["errors"], 1)

    def test_uses_existing_timeline_without_duplicate_boundary_hooks(self):
        labels = set()
        original = self.sdk.hooks.add_hook
        def exclusive(path, phase, label, action):
            if (path, label) in labels:
                return False
            labels.add((path, label))
            return original(path, phase, label, action)
        self.sdk.hooks.add_hook = exclusive
        self.start()
        self.assertTrue(self.trace.ready)
        self.assertEqual(len(labels), 3)
        self.assertFalse(any(path in (_START, _INIT) for path, _ in labels))

    def test_ignores_other_threads_and_expires(self):
        self.start()
        self.emit(_INIT, 0)
        with patch.object(decision._sd_thread, "get_ident", return_value=-1):
            self.emit(_TMS, 1, True)
        self.trace.start -= 6
        self.emit(_TMS, 1, False)
        self.trace.close()
        self.assertTrue(self.rows[-1]["expired"])
        self.assertEqual(self.rows[-1]["checks"], 0)

    def test_bounds_and_stack_mismatch(self):
        self.start()
        self.emit(_INIT, 0)
        for _ in range(100):
            self.emit(_TMS, 1, True)
        self.emit(_START, 1)
        self.trace.close()
        self.assertTrue(self.rows[-1]["truncated"])
        self.assertEqual(self.rows[-1]["gaps"], 1)
        self.assertLessEqual(len(self.rows), 49)
