"""Replay synthetic menu records without the game, network or SDK."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from experiments.windows.lobby_compare import LIMIT, _PRESS_LIMIT, _PRESS_PATHS, compare, main
from experiments.windows.spark_path import _PRESS_ROUTES


class StartupCompareTests(unittest.TestCase):
    download = "WillowGame.WillowGFxMoviePressStart:DownloadPatcherFiles"
    complete = "WillowGame.WillowGFxMoviePressStart:PatcherDownloadProcessComplete"
    notify = "GearboxFramework.SparkInterfaceImpl:SetTmsComplete"
    patch = "Engine.IniLocPatcher:DownloadFiles"

    def test_explicit_export_paths_match_instrumented_routes(self):
        routes = [kind + ":" + method for kind, methods in _PRESS_ROUTES.items() for method in methods]
        self.assertCountEqual(_PRESS_PATHS, routes)
        self.assertNotIn("spark_startup", compare([dict(action="sp_press_info")]))

    def test_export_menu_and_server_nesting_without_inferring_caller(self):
        secret = "PRIVATE_VALUE"
        for field in ("event", "action"):
            marker = {field: "sp_press"}
            entry = dict(marker, path=self.notify, order=1, enter=True, depth=3, t=11.125,
                         outer=[self.download, self.complete], boolean=True, has_owner=True, files=5,
                         signature=[secret], startup=secret, receiver=secret, arguments=secret)
            report = compare([dict(marker, installed=[self.notify, self.notify, secret]),
                              entry, dict(entry, enter=False, depth=2, boolean=False),
                              dict(entry, path=self.download, depth=1, outer=[], has_owner=False),
                              dict(entry, path=self.patch, depth=2, outer=[self.download], files=0)])
            startup = report["spark_startup"]
            self.assertEqual(startup["registered"], [self.notify])
            first, second, third, fourth = startup["events"]
            self.assertEqual(first, dict(path=self.notify, order=1, enter=True, depth=3,
                                         t=11.125, outer=[self.download, self.complete]))
            self.assertEqual(second, dict(path=self.notify, order=1, enter=False, depth=2,
                                          t=11.125, boolean=False))
            self.assertIs(third["has_owner"], False)
            self.assertEqual(fourth["files"], 0)
            self.assertNotIn(secret, json.dumps(report))
            self.assertFalse(startup["truncated"])

    def test_reject_unknown_frames_wrong_types_and_inconsistent_depth(self):
        row = dict(event="sp_press", path=self.notify, enter=True, order=1, depth=2, outer=[self.complete])
        invalid = [dict(path="Foo:SetTmsComplete"), dict(outer=["Foo:SetTmsComplete"]),
                   dict(outer=[self.complete, self.download]), dict(outer=[[self.complete]]),
                   dict(order=0), dict(order=True), dict(order=11), dict(enter=1), dict(depth=True),
                   dict(depth=0), dict(depth=49), dict(enter=False, depth=48), dict(gap=1)]
        result = compare([row | change for change in invalid])
        self.assertEqual(result["spark_startup"]["events"], [])
        limit = compare([dict(row, depth=48, outer=[self.complete] * 12, t=float("nan")),
                         dict(row, enter=False, depth=0, boolean=1, t=901)])
        a, b = limit["spark_startup"]["events"]
        self.assertEqual(len(a["outer"]), 12)
        self.assertNotIn("t", a)
        self.assertEqual(b, dict(path=self.notify, order=1, enter=False, depth=0))

    def test_gap_cannot_signal_completion_and_output_is_bounded(self):
        gap = dict(action="sp_press", path=self.notify, gap=True, boolean=True, enter=False,
                   order=1, depth=0, outer=[self.complete], success=True)
        report = compare([gap] * (_PRESS_LIMIT + 2))
        startup = report["spark_startup"]
        self.assertEqual(startup["events"], [dict(path=self.notify, gap=True)] * _PRESS_LIMIT)
        self.assertEqual(startup["gaps"], _PRESS_LIMIT + 2)
        self.assertTrue(startup["truncated"])
        self.assertEqual(report["calls"], {})
        self.assertEqual(report["events"], [])


class LobbyCompareTests(unittest.TestCase):
    def test_compare_process_in_both_log_formats(self):
        private = "PRIVATE_VALUE"
        for field in ("event", "action"):
            record = {field: "sp_timing", "ms": 0, "phase": "post", "ordinal": 1,
                      "method": "StartProcess", "current": -1, "same": True, "option": private}
            report = compare([{field: "sp_timing", "installed": ["StartProcess_post", private]},
                              record | dict(boolean=False), record | dict(ordinal=2, byte=0),
                              record | dict(ordinal=3, boolean=private, byte=True),
                              record | dict(method=private)])
            timing = report["spark_timing"]
            self.assertEqual(timing["registered"], ["StartProcess_post"])
            a, b, c = timing["events"]
            self.assertIs(a["boolean"], False)
            self.assertEqual(a["current"], -1)
            self.assertEqual(b["byte"], 0)
            self.assertNotIn("boolean", b)
            self.assertNotIn("boolean", c)
            self.assertNotIn("byte", c)
            self.assertNotIn(private, json.dumps(report))
    sample = dict(event="sample", map="MenuMap", t=100, status="active", local=1, net=0,
                  sessions=1, state=0, cached=0, match="SMT_Invalid",
                  flags=dict(NumPublicConnections=0, NumPrivateConnections=1, bShouldAdvertise=False),
                  spark=dict(instance=True, init=False, IsShiftEnabled=True, IsSparkEnabled=False))

    def test_steps_need_no_session_and_cannot_expose_arguments(self):
        row = dict(event="call", method="StartProcess", phase="post", t=98, code=0,
                   arguments="PRIVATE_VALUE")
        report = compare([row, row | dict(t=99, method="PerformStep", code="PRIVATE_VALUE"),
                          self.sample | dict(spark=dict(CurrentStep=0, IsTmsComplete=False,
                                                        Waiting="PRIVATE_VALUE", step="PRIVATE_VALUE"))])
        self.assertEqual([event["code"] for event in report["events"]], [0, None])
        self.assertEqual(report["last_menu"]["spark"], dict(CurrentStep=0, IsTmsComplete=False))
        self.assertNotIn("PRIVATE_VALUE", json.dumps(report))

    def test_local_settings_do_not_establish_remote_access_or_ui_privacy(self):
        result = compare([self.sample, self.sample | {"t": 103}])
        self.assertEqual(result["states"], {"0": 2})
        self.assertEqual(result["menu_span_s"], 3)
        self.assertEqual(result["last_menu"]["spark"], self.sample["spark"])
        self.assertEqual(result["last_menu"]["flags"], self.sample["flags"])
        self.assertTrue(result["visual_confirmation_required"])
        self.assertTrue({"private", "ready", "joined", "confirmed"}.isdisjoint(result))

    def test_menu_only_and_missing_state_is_not_zero(self):
        result = compare([dict(event="init"), dict(event="api"), self.sample,
                          self.sample | dict(t=102, state=3, map="Interlude_P"),
                          self.sample | dict(t=103, state=None, cached=False, status="absent")])
        self.assertEqual(result["samples"], dict(menu=2, other=1, active=1, absent=1))
        self.assertEqual(result["states"], {"0": 1, "unknown": 1})
        self.assertEqual(result["cached_states"], result["states"])
        self.assertEqual(result["last_menu"]["status"], "absent")
        self.assertEqual(result["last_active_menu"]["status"], "active")
        self.assertIsNone(compare([])["last_menu"])

    def test_request_return_and_callback_are_separate(self):
        row = dict(event="call", method="CreateOnlineGame", phase="pre", t=103,
                   flags=self.sample["flags"], ok=None)
        calls = compare([self.sample, row, row | dict(phase="post", ok=True),
                         row | dict(method="OnCreateOnlineGameComplete", phase="post", ok=False),
                         row | dict(method="StartOnlineGame", phase="post", ok=None)])["calls"]
        create = calls["CreateOnlineGame"]
        self.assertEqual(create["last_requested"], self.sample["flags"])
        self.assertEqual((create["pre"], create["post"], create["post_true"]), (1, 1, 1))
        self.assertEqual(calls["OnCreateOnlineGameComplete"]["post_false"], 1)
        self.assertEqual(calls["StartOnlineGame"]["post_false"], 0)

    def test_unknown_labels_and_wrong_types_never_echo(self):
        secret = "PRIVATE_VALUE"
        result = compare([self.sample | dict(status=secret, match=secret, net=7000000,
                          flags={secret: True, "bIsDedicated": 1, "NumPublicConnections": True},
                          spark={"init": secret, secret: False}, local=secret, owner=secret),
                          dict(event="call", method=secret, t=101, phase="pre")])
        self.assertNotIn(secret, json.dumps(result))
        self.assertEqual(result["last_menu"]["flags"], {})
        self.assertEqual(result["last_menu"]["spark"], {})
        self.assertIsNone(result["last_menu"]["net"])
        self.assertFalse(result["calls"])

    def test_monotonic_time(self):
        for t in (None, True, 99, -1, "100", float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                compare([self.sample, self.sample | dict(t=t)])

    def test_listener_presence_and_observer_limits(self):
        sample = self.sample | dict(signed_in=True, create_listeners=0, start_listeners=3,
                                    named=True, server_key=False, linked=False)
        report = compare([dict(event="init")] * 1398 + [dict(event="fault"), sample])
        self.assertTrue(report["capped"])
        self.assertEqual(report["faults"], 1)
        self.assertEqual(report["last_menu"]["create_listeners"], 0)
        self.assertIs(report["last_menu"]["linked"], False)
        self.assertTrue(report["last_menu"]["signed_in"])

    def test_distinguish_temporary_session_from_later_choice(self):
        friends = self.sample | dict(flags=dict(bAllowJoinViaPresenceFriendsOnly=True))
        request = dict(event="call", method="CreateOnlineGame", phase="post", t=100, ok=True)
        rows = [request, request | dict(key="Game"), friends, friends | dict(t=104),
                self.sample | dict(t=112), self.sample | dict(t=116, map="Interlude_P"),
                self.sample | dict(t=120)]
        result = compare(rows)
        self.assertEqual([(p["first"], p["last"], p["count"]) for p in result["menu_periods"]],
                         [(100, 104, 2), (112, 112, 1), (120, 120, 1)])
        self.assertEqual(result["events"], [dict(t=100, method="CreateOnlineGame", named=True, ok=True)])
        self.assertNotIn("private", result["menu_periods"][1])
        self.assertTrue(result["visual_confirmation_required"])

    def test_standalone_jsonl_bounds_and_safe_failures(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "PRIVATE_VALUE.jsonl"
            row = json.dumps(self.sample).encode()
            for data, code in ((row + b"\n", 0), (b"", 2), (row, 2), (b"{bad}\n", 2),
                               (b'{"t":1,"t":2}\n', 2), (b'{"t":NaN}\n', 2),
                               (b" " * LIMIT + b"\n", 2)):
                path.write_bytes(data)
                capture = StringIO()
                with redirect_stdout(capture):
                    self.assertEqual(main([path]), code)
                result = json.loads(capture.getvalue())
                if code:
                    self.assertEqual(result, {"invalid_report": True})
                else:
                    self.assertEqual(result["samples"]["menu"], 1)
