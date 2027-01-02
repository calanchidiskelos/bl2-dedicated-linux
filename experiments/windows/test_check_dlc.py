"""Synthetic observations following the Windows DlcTrace and InitWatch formats."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.windows import check_dlc, check_empty


def _trial():
    menu = dict(world="menumap", net=1, local=0, InstalledContent=36, RejectedContent=0,
                NamedDLCCompatibilityBundles=21, ContentPackages=0, bCanInstallCompatibilityContent=True,
                bDlcEnumOutstanding=False, bDlcOfferEnumInstallPending=True, bDlcOfferEnumOutstanding=False)
    dust = dict(menu, world="interlude_p", ContentPackages=21, bCanInstallCompatibilityContent=False,
                bDlcOfferEnumInstallPending=False)
    # RefreshDLCComplete hooks are absent in the native run. InstallPending
    # remains true in the menu even after enumeration is finished.
    dlc = [dict(t=0.001, begin=True),
           dict(menu, t=5.099, InstalledContent=0, NamedDLCCompatibilityBundles=0,
                bCanInstallCompatibilityContent=False, bDlcOfferEnumInstallPending=False),
           dict(t=7.503, request="RefreshDLC", compatibility=True, world_at_request="menumap"),
           dict(t=7.510, call="FindDLC", phase="pre"),
           dict(t=7.513, call="FindDLC", phase="post"),
           dict(t=7.517, refresh_result=True)]
    dlc.extend(dict(menu, t=t) for t in (10.028, 10.959, 11.963, 13.950))
    dlc.extend([dict(t=16.958, travel_ready=True), dict(menu, t=17),
                dict(dust, world="loader", level="interlude_p", t=22.3), dict(dust, t=566.002)])
    startup = [dict(t=0, begin=True), dict(t=2, world="menumap", live=None),
               dict(t=71.0154, world="interlude_p", level=None, net=1, local=0, players=0,
                    pending=False, live=dict(has_compatibility=True, needs_pack=False))]
    return dlc, startup


class CheckDlcTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.observer = Path(private.name)
        self.dlc, self.startup = _trial()

    def write(self):
        for name, rows in (("dlc", self.dlc), ("startup", self.startup)):
            data = "".join(json.dumps(row) + "\r\n" for row in rows)
            (self.observer / (name + ".jsonl")).write_bytes(data.encode("utf-8"))

    def check(self):
        self.write()
        return check_dlc.check_dlc(self.observer)

    def test_fixed_requires_two_caverns_samples_and_unchanged_refresh(self):
        def fixed():
            return check_dlc.evaluate(self.dlc, self.startup, fixed=True)
        self.assertFalse(fixed()["ready"])
        self.dlc[-2]["level"] = self.dlc[-1]["world"] = "caverns_p"
        self.assertFalse(fixed()["ready"])
        self.startup[-1]["world"] = "caverns_p"
        self.assertFalse(self.check()["ready"])
        result = check_dlc.check_dlc(self.observer, fixed=True)
        self.assertTrue(result["ready"] and result["caverns"])
        self.assertNotIn("the_dust", result)
        for row, change in ((self.dlc[-1], dict(world="interlude_p")),
                            (self.startup[-1], dict(level="caverns_p")),
                            (self.dlc[2], dict(compatibility=False)),
                            (self.dlc[10], dict(t=14.1)),
                            (self.dlc[-1], dict(RejectedContent=1)),
                            (self.startup[-1], dict(pending=True))):
            with self.subTest(change=change), patch.dict(row, change):
                self.assertFalse(fixed()["ready"])
        self.assertFalse(check_dlc.evaluate(self.dlc, self.startup, fixed=1)["ready"])

    def test_six_metrics_and_observed_menu_interval(self):
        result = self.check()
        self.assertTrue(result["ready"])
        self.assertFalse(result["failed"] or result["insufficient_evidence"])
        self.assertEqual(result["requests"], 1)
        self.assertEqual(result["completions"], 0)
        self.assertEqual(result["wait_ms"], 6930)
        self.assertTrue(result["idle_sample"])
        self.assertEqual([result[k] for k in ("InstalledContent", "RejectedContent",
                                              "NamedDLCCompatibilityBundles", "ContentPackages")],
                         [36, 0, 21, 21])
        self.assertIs(result["HasCompatibilityData"], True)
        self.assertIs(result["NeedsCompatibilityPack"], False)

    def test_missing_late_or_busy_sample_is_not_proof_of_failure(self):
        for change in (dict(bDlcEnumOutstanding=True), dict(bDlcOfferEnumOutstanding=True),
                       dict(bCanInstallCompatibilityContent=False), dict(RejectedContent=1),
                       dict(InstalledContent=0), dict(local=1)):
            with self.subTest(change=change):
                self.dlc, self.startup = _trial()
                self.dlc[6].update(change)
                result = self.check()
                self.assertEqual(result["wait_ms"], 5999)
                self.assertFalse(result["ready"] or result["failed"])
                self.assertTrue(result["insufficient_evidence"])
        del self.dlc[6:10]
        result = self.check()
        self.assertTrue(result["insufficient_evidence"])
        self.assertFalse(result["enumerated"])
        self.assertNotIn("wait_ms", result)

    def test_millisecond_precision_around_six_second_boundary(self):
        for first, ready in ((10.957, True), (10.958, False), (10.959, False)):
            with self.subTest(first=first):
                self.dlc[6]["t"] = first
                result = self.check()
                self.assertEqual(ready, result["ready"])
                self.assertFalse(result["failed"])
        self.dlc[6:10] = [dict(t=11, call="RefreshDLCComplete", phase="post")]
        self.assertTrue(self.check()["wait_short"])
        self.assertTrue(self.check()["failed"])
        self.dlc[6]["t"] = 10
        self.assertTrue(self.check()["ready"])

    def test_definitely_too_short_even_without_completion_hook(self):
        self.dlc[6:10] = []
        self.dlc[6]["t"] = 13
        result = self.check()
        self.assertTrue(result["failed"] and result["wait_short"])
        self.assertFalse(result["insufficient_evidence"])

    def test_refresh_order_failures_and_duplicates(self):
        for i, change in ((2, dict(compatibility=False)), (2, dict(world_at_request="loader")),
                          (2, dict(request="Other")), (5, dict(refresh_result=False)),
                          (5, dict(failure="PRIVATE")), (10, dict(travel_ready=False))):
            with self.subTest(change=change):
                self.dlc, self.startup = _trial()
                self.dlc[i].update(change)
                self.assertTrue(self.check()["failed"])
        for i in (2, 5, 10):
            self.dlc, self.startup = _trial()
            self.dlc.insert(i, self.dlc[i])
            self.assertTrue(self.check()["failed"])
        self.dlc, self.startup = _trial()
        self.dlc[1]["refresh_result"] = self.dlc[5].pop("refresh_result")
        self.assertTrue(self.check()["failed"])

    def test_no_final_backfill_across_maps_or_prior_good_sample(self):
        for change in (dict(world="loader", level="interlude_p"), dict(world="other"),
                       dict(local=1), dict(net=True), dict(net=2)):
            with self.subTest(change=change):
                self.dlc, self.startup = _trial()
                self.dlc.append(dict(self.dlc[-1], **change))
                self.assertFalse(self.check()["ready"])
                self.dlc.pop()
                self.startup.append(dict(self.startup[-1], **change))
                self.assertFalse(self.check()["ready"])
        self.dlc, self.startup = _trial()
        self.startup.append(dict(self.startup[-1], live=None))
        result = self.check()
        self.assertTrue(result["insufficient_evidence"])
        self.assertNotIn("NeedsCompatibilityPack", result)

    def test_strict_manager_flags_and_counters(self):
        for key in ("bDlcEnumOutstanding", "bDlcOfferEnumOutstanding", "bDlcOfferEnumInstallPending"):
            for value in (True, 0, None):
                self.dlc, self.startup = _trial()
                self.dlc[-1][key] = value
                self.assertFalse(self.check()["idle"])
        for key in ("InstalledContent", "RejectedContent", "NamedDLCCompatibilityBundles", "ContentPackages"):
            self.dlc, self.startup = _trial()
            self.dlc[-1][key] += 1
            self.assertTrue(self.check()["failed"])
            self.dlc[-1][key] = False
            result = self.check()
            self.assertTrue(result["insufficient_evidence"])
            self.assertNotIn(key, result)
        for key in ("has_compatibility", "needs_pack"):
            self.dlc, self.startup = _trial()
            live = self.startup[-1]["live"]
            live[key] = not live[key]
            self.assertTrue(self.check()["failed"])
            live[key] = 0
            self.assertTrue(self.check()["insufficient_evidence"])

    def test_invalid_or_partial_snapshot_and_concurrent_write(self):
        read = check_empty._rows
        path = self.observer / "dlc.jsonl"
        self.assertFalse(check_dlc.check_dlc(self.observer)["snapshot_ok"])
        for tail in (b'{"t":600', b'{"x":0,"x":1}\n', b'{"t":NaN}\n', b'{"t":2}\n'):
            self.write()
            path.write_bytes(path.read_bytes() + tail)
            self.assertFalse(check_dlc.check_dlc(self.observer)["snapshot_ok"])

        def append(path):
            rows = read(path)
            with path.open("ab") as stream:
                stream.write(b'{"t":600}\n')
            return rows

        with patch.object(check_empty, "_rows", side_effect=append):
            self.assertFalse(self.check()["snapshot_ok"])

    def test_limit_is_reported_for_historical_data(self):
        self.dlc.extend([self.dlc[-1]] * (250 - len(self.dlc)))
        result = self.check()
        self.assertTrue(result["ready"] and result["capped"])
        self.dlc.append(self.dlc[-1])
        self.assertFalse(self.check()["snapshot_ok"])

    def test_cli_writes_only_signals_and_counts(self):
        self.dlc[-1]["entries"] = {"private": "PRIVATE_LABEL"}
        self.startup[-1]["private"] = "PRIVATE_LABEL"
        for code in (0, 4, 3):
            if code == 4:
                self.dlc[-1]["RejectedContent"] = 34
            if code == 3:
                self.dlc[-1]["RejectedContent"] = "PRIVATE_LABEL"
            self.write()
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(check_dlc.main(["--observer", str(self.observer)]), code)
            result = json.loads(output.getvalue())
            self.assertTrue(all(type(v) in (int, bool) for v in result.values()))
            self.assertNotIn("PRIVATE_LABEL", output.getvalue())
            self.assertNotIn(self.observer.name, output.getvalue())
