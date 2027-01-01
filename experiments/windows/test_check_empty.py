"""Synthetic Windows snapshots only. No account, game or network access."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_evidence
import test_loader_trial
from experiments.windows import check_empty as checker
from experiments.windows.test_check_dlc import _trial as dlc_trial


def _trial():
    # Extend the same synthetic snapshots used by the Linux evidence gates.
    campaign = test_evidence.CampaignReadiness()
    campaign.setUp()
    campaign.content["world"] = campaign.rows[0]["world"] = "interlude_p"
    for row in campaign.rows[1:3]:
        row.update(complete=True, statuses=287, progress=287, sets=287, resolved=287,
                   subsets=287, mismatches=[], selected=False, selected_field=False,
                   no_active=True)
    world = [dict(event="init"), dict(event="ready")] + [
        dict(row, identities=0, loading=0, streaming=7, level=None)
        for row in test_evidence.idle()]
    loader = test_loader_trial.LoaderGateTests()
    loader.setUp()
    location = dict(expected=73, entries=73, matches=73, extra=0, bits=73, bytes=16)
    loader.steps[-1:-1] = [
        dict(location, phase="mapped", stations=name, t=t)
        for name, t in (("before", 6), ("after", 7), ("retained", 15))]
    lan = test_evidence.DiscoveryEvidence()
    lan.setUp()
    advertised = dict(level=50, mode=2, verified=True)
    empty = dict(field=None, getter=None)
    dlc, startup = dlc_trial()
    startup[-1].update(campaign.rows[0])
    startup[-1]["t"] = 48
    startup.extend(campaign.rows[1:3])
    startup.extend(dict(row, t=62) for row in campaign.rows[3:])
    return dict(
        world=world, startup=startup, dlc=dlc,
        compare=loader.events, loader=loader.steps,
        lan=[dict(action="campaign_before"), dict(action="campaign_after", campaign=advertised),
             dict(action="request"), dict(action="returned", accepted=True),
             dict(lan.row, campaign=advertised, t=16), dict(lan.row, campaign=advertised, t=19)],
        mission=[dict(before=empty, saved=None, complete=True),
                 dict(retained=empty, ready=True, bound=False, complete=True)],
        join=[dict(join_status="hooks", failures=[], waiting=True, count=36)] + [
            dict(join_status=label, game_state=n, gri_state=n, local=0, players=0)
            for label, n in (("baseline", 0), ("advance", 1), ("advance", 2), ("ready", 2))],
    )


class EmptyTrialTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.log = self.root / "Launch.log"
        self.log.write_text(test_evidence.MENU + test_evidence.MAP, encoding="utf-8")
        self.rows = _trial()
        for name in self.rows:
            self.write(name)

    def write(self, name):
        data = "".join(json.dumps(row) + "\r\n" for row in self.rows[name])
        (self.root / (name + ".jsonl")).write_bytes(data.encode("utf-8"))

    def check(self, udp=10., beacon=3.):
        return checker.check_empty(self.root, self.log, udp, beacon)

    def test_complete_native_trial(self):
        self.assertTrue(self.check()["ready"])
        self.log.write_text(test_evidence.MAP, encoding="utf-16")
        self.assertTrue(self.check()["ready"])
        self.assertTrue(all(type(v) is bool for v in self.check().values()))

    def test_incomplete_or_failed_launch(self):
        for log in (test_evidence.MAP.rstrip(), test_evidence.MAP + "Fatal error!\n"):
            self.log.write_text(log, encoding="utf-8")
            self.assertFalse(self.check()["ready"])
        self.log.write_text(test_evidence.MAP, encoding="utf-8")
        path = self.root / "world.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"players": 0', b'"players": 1, "players": 0'))
        self.assertFalse(self.check()["ready"])

    def test_require_measured_durations(self):
        for bad in (None, float("inf"), float("nan"), 0, "20", True, -1):
            self.assertFalse(self.check(udp=bad)["ready"])
            self.assertFalse(self.check(beacon=bad)["ready"])
        self.assertFalse(self.check(udp=9.99)["ready"])
        self.assertFalse(self.check(beacon=2.99)["ready"])

    def test_reject_incomplete_or_corrupt_observations(self):
        for name in self.rows:
            path = self.root / (name + ".jsonl")
            data = path.read_bytes()
            path.unlink()
            self.assertFalse(self.check()["ready"], name)
            for invalid in (data.rstrip(), data + b"{}\r", b"[]\n", b'{"a":NaN}\n', b"\xff\n"):
                path.write_bytes(invalid)
                self.assertFalse(self.check()["ready"], name)
            path.write_bytes(data)
        self.log.unlink()
        self.assertFalse(self.check()["ready"])

    def test_reject_changed_snapshot(self):
        read = checker._rows
        def append(path):
            result = read(path)
            with path.open("ab") as out:
                out.write(b'{"private":true}\n')
            return result
        with patch.object(checker, "_rows", append):
            self.assertEqual(self.check(), {"ready": False})

    def test_independent_gates(self):
        for name, index, change in (
                ("world", -1, dict(local=1)), ("world", -1, dict(seconds=1)),
                ("lan", -1, dict(campaign=dict(mode=1, level=50, verified=True))),
                ("lan", -1, dict(campaign=dict(mode=2, level=51, verified=True))),
                ("lan", -1, dict(lan_port=7777)), ("join", -1, dict(gri_state=1)),
                ("loader", -2, dict(entries=72)), ("compare", -1, dict(mode=1)),
                ("startup", 4, dict(resolved=286)), ("mission", -1, dict(bound=True)),
                ("dlc", -1, dict(RejectedContent=1)),
                ("dlc", 2, dict(compatibility=False)), ("dlc", 5, dict(refresh_result=False)),
                ("dlc", 10, dict(t=14.1))):
            with self.subTest(name=name, change=change):
                with patch.dict(self.rows[name][index], change):
                    self.write(name)
                    self.assertFalse(self.check()["ready"])
                self.write(name)
        self.assertTrue(self.check()["ready"])

    def test_earlier_guest_or_restart_invalidates_trial(self):
        for event in (dict(event=test_evidence.LOGIN), dict(event="init"),
                      test_evidence.sample(1., world="MenuMap", players=1)):
            self.rows["world"].insert(2, event)
            self.write("world")
            self.assertFalse(self.check()["ready"])
            self.rows["world"].pop(2)


if __name__ == "__main__":
    unittest.main()
