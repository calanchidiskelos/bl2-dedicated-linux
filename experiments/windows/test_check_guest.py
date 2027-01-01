"""Synthetic, anonymous Windows observations. No game or network access."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.windows import check_guest as checker


LOG = "Log: Bringing World Interlude_P.TheWorld up for play\r\n"


def _trial():
    def sample(event, t, n=1):
        return dict(event=event, wall=1000 + t, seconds=t, world="Interlude_P", game="WillowCoopGameInfo",
                    loading=0, streaming=7, level=None, net=1, local=0, limit=1, players=n, identities=n)

    timer = "Engine.GameInfo:Timer"
    world = [dict(event="init", wall=1000), dict(event="ready", wall=1001),
             sample(timer, 9, 0), sample("begin/Engine.GameInfo:PreLogin", 11, 0),
             dict(sample("Engine.GameInfo:PreLogin", 11, 0), prelogin_error=False, prelogin_code=False),
             sample("begin/WillowGame.WillowCoopGameInfo:PostLogin", 12),
             sample("Engine.GameInfo:PostLogin", 12), sample("WillowGame.WillowGameInfo:PostLogin", 12),
             sample("WillowGame.WillowCoopGameInfo:PostLogin", 12)]
    world.extend(sample(timer, t) for t in (15, 20, 25))
    join = [dict(join_status="hooks", failures=[], waiting=True, count=36, t=2)] + [
        dict(join_status=label, game_state=n, gri_state=n, local=0, players=0, t=t)
        for label, n, t in (("baseline", 0, 3), ("advance", 1, 4), ("advance", 2, 5), ("ready", 2, 6))]
    for event, phase, t in (("PostLogin", "pre", 12), ("PostLogin", "post", 12),
                            ("WaitForGRI", "pre", 13), ("ClientPublishCachedSaveGameToPRI", "pre", 13),
                            ("WaitForGRI", "post", 13), ("ServerUpdatePRIWithSaveGame", "post", 14),
                            ("ApplyPlayerSaveGameData", "post", 15), ("ApplyWeaponSaveGameData", "post", 15),
                            ("ApplyInventorySaveGameData", "post", 15)):
        join.append(dict(join_event=event, phase=phase, t=t, players=1, gri_state=2, loaded=True,
                         pawn=True, pri_level=50, nested=["WaitForGRI"] if event.startswith("Client") else []))
    for i, row in enumerate(join, 1):
        row["seq"] = i
    pawn = dict(owner=True, loaded=True, possessed=True, weapon=True, inventory_manager=True,
                inventory_head=True, shield_capacity_positive=True, saving=False, mode=2,
                pri_level=50, save_level=50, level=50)
    startup = [dict(t=0, begin=True), dict(t=11, guest_boundary="prelogin", players=0),
               dict(t=16, character=pawn)]
    return dict(world=world, join=join, startup=startup)


class GuestTrialTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.log = self.root / "Launch.log"
        self.log.write_bytes(LOG.encode("utf-16"))
        self.trial = _trial()
        for name in self.trial:
            self.write(name)

    def write(self, name):
        data = "".join(json.dumps(r) + "\r\n" for r in self.trial[name])
        (self.root / (name + ".jsonl")).write_bytes(data.encode("utf-8"))

    def check(self, udp=10):
        return checker.check_guest(self.root, self.log, udp)

    def test_completed_single_admission_with_nested_callbacks(self):
        result = self.check()
        self.assertTrue(result["ready"])
        self.assertTrue(result["equipment_loaded"])
        self.assertTrue(all(type(v) in (bool, int) for v in result.values()))
        self.log.write_bytes(LOG.encode("utf-8"))
        self.assertTrue(self.check()["ready"])

    def test_empty_and_pending_handshake(self):
        for world, join, startup in ((3, 5, 1), (6, 6, 2), (8, 6, 2), (11, 7, 2)):
            self.trial = _trial()
            for name, count in (("world", world), ("join", join), ("startup", startup)):
                self.trial[name] = self.trial[name][:count]
                self.write(name)
            self.assertFalse(self.check()["ready"])

    def test_no_equipment_inferred_from_login_or_partial_approval(self):
        for name, i, update in (("join", 8, dict(nested=[])), ("join", -2, dict(pawn=False)),
                                ("join", -1, dict(loaded=False)), ("join", -3, dict(pri_level=49)),
                                ("startup", -1, dict(t=14)), ("startup", -1, dict(character={})),
                                ("startup", -1, dict(character_error="probe"))):
            with self.subTest(update=update):
                self.trial = _trial()
                self.trial[name][i].update(update)
                self.write("join")
                self.write("startup")
                result = self.check()
                self.assertTrue(result["ready"])
                self.assertFalse(result["equipment_loaded"])

    def test_reject_logout_reconnect_mismatch_and_stopped_clocks(self):
        for name, i, update in (
                ("world", -1, dict(players=0)), ("world", -1, dict(identities=True)),
                ("world", -1, dict(local=1)), ("world", -2, dict(world="Loader")),
                ("world", -1, dict(net=2)), ("world", -2, dict(event="begin/Engine.GameInfo:Logout")),
                ("world", -1, dict(event="Engine.GameInfo:PostLogin")), ("world", -1, dict(wall=1045)),
                ("world", -1, dict(seconds=20)), ("world", -1, dict(seconds=19)),
                ("world", 4, dict(prelogin_error=True)), ("world", 7, dict(event="Engine.GameInfo:PostLogin")),
                ("join", 4, dict(local=1)), ("join", 5, dict(seq=1)), ("join", 6, dict(phase="pre")),
                ("join", -1, dict(join_event="Logout")), ("startup", -1, dict(before_logout={})),
                ("startup", 1, dict(t=8)), ("startup", -1, dict(guest_boundary="prelogin"))):
            with self.subTest(name=name, update=update):
                self.trial = _trial()
                self.trial[name][i].update(update)
                for key in self.trial:
                    self.write(key)
                self.assertFalse(self.check()["ready"])

    def test_stale_and_exhausted_observer(self):
        last = (self.root / "world.jsonl").stat().st_mtime_ns
        with patch.object(checker.time, "time_ns", return_value=last + 11 * 10**9):
            self.assertFalse(self.check()["ready"])
        self.trial["world"].extend([self.trial["world"][-1]] * (1600 - len(self.trial["world"])))
        self.write("world")
        self.assertFalse(self.check()["ready"])

    def test_bad_udp_or_launch(self):
        for udp in (None, float("inf"), float("nan"), 9.99, False, -1, "19"):
            self.assertFalse(self.check(udp)["ready"])
        for data in (LOG.strip(), LOG + LOG, LOG + "Fatal error!\n", LOG.replace("Interlude_P", "Loader")):
            self.log.write_bytes(data.encode("utf-8"))
            self.assertFalse(self.check()["ready"])

    def test_bad_streams_and_concurrent_write(self):
        path = self.root / "startup.jsonl"
        for tail in (b'{"private":', b'{"x":0,"x":1}\n', b'{"t":NaN}\n', b'\xff\n'):
            self.write("startup")
            path.write_bytes(path.read_bytes() + tail)
            self.assertFalse(self.check()["snapshot_ok"])
        self.write("startup")
        read = checker._rows

        def append_after_read(file):
            rows = read(file)
            if file == path:
                with file.open("ab") as writer:
                    writer.write(b'{"before_logout":{},"t":22}\n')
            return rows

        with patch.object(checker, "_rows", side_effect=append_after_read):
            self.assertFalse(self.check()["snapshot_ok"])
        path.unlink()
        self.assertFalse(self.check()["ready"])

    def test_cli_no_passthrough(self):
        self.trial["world"][-1]["extra"] = "PRIVATE"
        self.write("world")
        self.log.write_bytes((LOG + "PRIVATE\n").encode("utf-8"))
        for udp, code in (("10", 0), ("9", 3)):
            with redirect_stdout(StringIO()) as output:
                result = checker.main(["--observer", str(self.root), "--launch-log", str(self.log),
                                       "--udp-seconds", udp])
            self.assertEqual(code, result)
            self.assertEqual(json.loads(output.getvalue())["ready"], code == 0)
            self.assertNotIn("PRIVATE", output.getvalue())
            self.assertNotIn(self.root.name, output.getvalue())
