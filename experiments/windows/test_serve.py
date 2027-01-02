"""Synthetic Windows service checks. Never invoke a real game, client or network."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows import run_empty as run


def inventory():
    names = ["profile.bin"] + [f"Save{i:04}.sav" for i in range(1, 8)]
    names += [f"Save{i:04}.sav.bak" for i in range(1, 7)]
    meta = b'"root" "2" "size" "0" "localtime" "0" "time" "0" "remotetime" "0" "sha" "" ' \
           b'"syncstate" "2" "persiststate" "0" "platformstosync2" "1"'
    prefix = b'"My games/Borderlands 2/WillowGame/SaveData/76561197960265729/'
    rows = [prefix + name.encode() + b'" {' + meta + b'}' for name in names]
    return b'"49520"\n{\n"ChangeNumber" "3"\n"OSType" "16"\n' + b"\n".join(rows) + b'\n}', rows


class Reuse(unittest.TestCase):
    def test_unsupported_capacities_never_read_steam_state(self):
        with patch.object(run, "snapshot") as take:
            for fixed, capacity in ((False, 4), (True, 2), (True, True), (True, 4.0), ("caverns", 4)):
                with self.assertRaises(ValueError):
                    run.launch(None, None, None, fixed=fixed, capacity=capacity)
            take.assert_not_called()

    def test_four_slot_restore_and_invalid_configuration(self):
        ini = run.lab.CONFIG
        main = Path("sdk_mods/__main__.py")
        previous = {main: b"old", ini: b"LocalOptions=" + run.lab.compose.OPTIONS.encode()}
        configured = {main: b"new", ini: previous[ini].replace(b"MaxPlayers=1", b"MaxPlayers=4")}
        control = Mock(path=self.root)
        for path, data in previous.items():
            (self.root / path).parent.mkdir(parents=True)
            (self.root / path).write_bytes(data)
        with run.temporary_sensor(self.root, control, previous, configured):
            for path, data in configured.items():
                self.assertEqual((self.root / path).read_bytes(), data)
        configured[ini] += b"\nOther=True"
        with self.assertRaises(ValueError), run.temporary_sensor(self.root, control, previous, configured):
            self.fail("unexpected configuration")
        for path, data in previous.items():
            self.assertEqual((self.root / path).read_bytes(), data)

    def test_caverns_restores_only_verified_private_sensor(self):
        relative = Path("sdk_mods/__main__.py")
        path = self.root / relative
        path.parent.mkdir()
        path.write_bytes(b"previous")
        old = {relative: b"previous"}
        new = {relative: b"caverns"}
        control = Mock(path=self.root)
        with self.assertRaisesRegex(RuntimeError, "test crash"):
            with run.temporary_sensor(self.root, control, old, new):
                self.assertEqual(path.read_bytes(), new[relative])
                raise RuntimeError("test crash")
        self.assertEqual(path.read_bytes(), old[relative])
        for invalid in [old, {**new, Path("not-allowed"): b"other"}]:
            with self.assertRaises(ValueError), run.temporary_sensor(self.root, control, old, invalid):
                self.fail("unexpected overlay")
        with self.assertRaises(ValueError), run.temporary_sensor(self.root, control, old, new):
            path.write_bytes(b"changed")
        self.assertEqual(path.read_bytes(), b"changed")
        self.assertEqual((self.root / "original.py").read_bytes(), old[relative])

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory())).resolve()
        stack.enter_context(patch.object(Path, "home", return_value=self.root))
        self.profile = self.root / "Steam/userdata/1"
        self.payload = b"Z" * 357
        self.digest = hashlib.sha1(self.payload).hexdigest().encode()
        self.data = (inventory()[0].replace(b'"size" "0"', b'"size" "357"', 1)
                     .replace(b'"localtime" "0"', b'"localtime" "123"', 1)
                     .replace(b'"time" "0"', b'"time" "123"', 1)
                     .replace(b'"sha" ""', b'"sha" "' + self.digest + b'"', 1)
                     .replace(b'"syncstate" "2"', b'"syncstate" "4"', 1))

    def test_only_generated_profile_can_hold_data(self):
        def accepted(data, digest=self.digest):
            return run.zero_length_index(data, self.profile, generated_sha=digest)
        self.assertTrue(accepted(self.data))
        self.assertFalse(accepted(self.data, None))
        self.assertFalse(accepted(self.data, b"0" * 40))
        self.assertFalse(accepted(inventory()[0]))
        for field, replacement in [(b'"357"', b'"358"'), (b'"123"', b'"0"'),
                                   (b'"remotetime" "0"', b'"remotetime" "1"'),
                                   (b'"syncstate" "4"', b'"syncstate" "2"'),
                                   (b'"size" "0"', b'"size" "357"')]:
            with self.subTest(field=field):
                self.assertFalse(accepted(self.data.replace(field, replacement, 1)))

    def test_cloud_requires_exact_local_profile_and_empty_slots(self):
        config = self.profile / "7/remote/sharedconfig.vdf"
        config.parent.mkdir(parents=True)
        config.write_bytes(b'"49520"{"cloudenabled" "0"}')
        index = self.profile / "49520/remotecache.vdf"
        index.parent.mkdir()
        index.write_bytes(self.data)
        docs = self.root / "Documents"
        file = docs / "My Games/Borderlands 2/WillowGame/SaveData/76561197960265729/profile.bin"
        file.parent.mkdir(parents=True)
        state = dict(steam_path=str(self.root / "Steam/steam.exe"), docs=str(docs))
        game = self.root / "Steam/steamapps/common/Borderlands 2"
        def accepted():
            return run.cloud_disabled(game, state, reuse=True)
        self.assertFalse(accepted())
        file.write_bytes(self.payload)
        self.assertTrue(accepted())
        self.assertFalse(run.cloud_disabled(game, state))
        file.write_bytes(b"X" * 357)
        self.assertFalse(accepted())
        file.write_bytes(self.payload)
        config.write_bytes(b'"49520"{"cloudenabled" "1"}')
        self.assertFalse(accepted())
        config.write_bytes(b'"49520"{"cloudenabled" "0"}')
        file.with_name("Save0001.sav").write_bytes(b"synthetic")
        self.assertFalse(accepted())
        self.assertEqual(index.read_bytes(), self.data)
        self.assertEqual(file.read_bytes(), self.payload)

    def trial_setup(self):
        trial = self.root / "bl2-empty-12345678"
        files = {Path("sdk_mods/__main__.py"): b"fixture"}
        (trial / run.lab.WIN).mkdir(parents=True)
        (trial / run.lab.WIN / "Borderlands2.exe").write_bytes(b"test")
        (trial / "sdk_mods").mkdir()
        (trial / "sdk_mods/__main__.py").write_bytes(b"fixture")
        control = Mock(path=self.root / "control")
        control.path.mkdir()
        log = self.root / "Launch.log"
        log.write_bytes(b"old")
        return trial, files, control, log

    def test_reuse_archives_telemetry_only(self):
        trial, files, control, log = self.trial_setup()
        snapshot = trial / "sdk_mods/community_status.json"
        snapshot.write_bytes(b"old")
        telemetry = trial / "sdk_mods/world.jsonl"
        telemetry.write_bytes(b"previous")
        with patch.object(run.lab, "EXE_SHA", hashlib.sha256(b"test").hexdigest()):
            self.assertEqual(run.reuse_copy(self.root, files, control, log), trial)
        self.assertFalse(log.exists() or telemetry.exists())
        self.assertFalse(snapshot.exists())
        self.assertEqual((control.path / "previous/community_status.json").read_bytes(), b"old")
        self.assertEqual((control.path / "previous/Launch.log").read_bytes(), b"old")
        self.assertEqual((control.path / "previous/world.jsonl").read_bytes(), b"previous")
        self.assertEqual((trial / "sdk_mods/__main__.py").read_bytes(), b"fixture")

    def test_control_tracks_four_live_slots_and_forgets_stale_counts(self):
        from experiments.windows.community_status import _cs_snapshot
        watch = run.ServerControl.__new__(run.ServerControl)
        watch.path, watch.pid = self.root, 123
        file = self.root / "community_status.json"
        def update():
            state = run.community_sample(self.root, watch.pid)
            watch.write("serving", dict(capacity_four=True, **state))
            return json.loads((watch.path / "status.json").read_text())
        self.assertFalse(update()["ready"])
        for count in (0, 1, 2, 3, 4, 3, 4, 0):
            live = _cs_snapshot(watch.pid, run.time.monotonic(), 1, 0, count, count, 4-count, True, True)
            file.write_text(json.dumps(live))
            state = update()
            self.assertTrue(state["ready"])
            self.assertEqual(state["accepting"], count < 4)
            self.assertEqual(state["empty"], count == 0)
            self.assertEqual((state["players"], state["open_slots"]), (count, 4-count))
        watch.pid += 1
        expired = update()
        self.assertFalse(expired["ready"] or expired["accepting"] or expired["empty"])
        self.assertNotIn("players", expired)
        self.assertNotIn("open_slots", expired)

    def test_reuse_rejects_modified_or_ambiguous_trial_before_archiving(self):
        trial, files, control, log = self.trial_setup()
        with self.assertRaises(ValueError):
            run.reuse_copy(self.root, files, control, log)
        with patch.object(run.lab, "EXE_SHA", hashlib.sha256(b"test").hexdigest()):
            (trial / "sdk_mods/__main__.py").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                run.reuse_copy(self.root, files, control, log)
            (trial / "sdk_mods/__main__.py").write_bytes(b"fixture")
            (self.root / "bl2-empty-12345679").mkdir()
            with self.assertRaises(ValueError):
                run.reuse_copy(self.root, files, control, log)
        self.assertEqual(log.read_bytes(), b"old")
        self.assertFalse((control.path / "previous").exists())


class Service(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(TemporaryDirectory())).resolve()
        self.local = self.base / "AppData"
        self.local.mkdir()
        docs = self.base / "Documents"
        docs.mkdir()
        self.control = self.local / "Server"
        self.game = self.base / "Steam/steamapps/common/Borderlands 2"
        self.child = Mock(pid=73)
        self.child.poll.return_value = None
        self.state = dict(isolated=True, admin=False, desktop=True, steam=True,
                          steam_pid=123, steam_path=str(self.base / "Steam/steam.exe"),
                          docs=str(docs), servers=[], game=[], beacon=[])
        self.live = dict(self.state, servers=[73], game=[73], beacon=[73])
        self.clock = 0
        stack.enter_context(patch.object(Path, "home", return_value=self.base))
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.local)))
        stack.enter_context(patch.object(run.lab, "runtime_missing", return_value=[]))
        stack.enter_context(patch.object(run.lab, "build", return_value=({}, {"args": ["server"]})))
        stack.enter_context(patch.object(run, "copy_game"))
        self.cloud = stack.enter_context(patch.object(run, "cloud_disabled", return_value=True))
        self.snapshot = stack.enter_context(patch.object(run, "snapshot"))
        self.start = stack.enter_context(patch.object(run.subprocess, "Popen", return_value=self.child))
        self.ready = stack.enter_context(patch.object(run.check_empty, "check_empty",
                                                     return_value={"ready": True, "dedicated": True}))
        stack.enter_context(patch.object(run.time, "monotonic", side_effect=lambda: self.clock))
        self.sleep = stack.enter_context(patch.object(run.time, "sleep"))

    def read(self):
        return json.loads((self.control / "status.json").read_text())

    def invoke(self, *samples):
        self.snapshot.side_effect = [self.state, self.state, *samples]
        run.launch(self.game, None, None, control_dir=self.control)
        return self.read()

    def test_server_runs_past_startup_deadline_until_stop(self):
        def watch(_):
            report = self.read()
            self.assertTrue(report["ready"] and report["dedicated"])
            self.assertEqual(report["phase"], "serving")
            self.assertEqual(report["pid"], 73)
            self.assertNotIn(str(self.base), json.dumps(report))
            if self.clock > 205:
                (self.control / "STOP").touch()
            self.clock += 210
        self.sleep.side_effect = watch
        last = self.invoke(self.live, self.live)
        self.assertEqual(last["phase"], "stopped")
        self.assertFalse(last["ready"])
        self.assertTrue(last["stop_requested"])
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once_with(timeout=15)
        self.start.assert_called_once()

    def test_private_adapter_fails_closed_outside_the_specific_trial(self):
        private = dict(self.state, isolated=False, private_lab=True)
        self.assertIn("network_connected", run.blockers(private))
        self.assertIn("network_connected", run.blockers(private, private=True))
        self.assertNotIn("network_connected", run.blockers(private, reuse=True, private=True))
        for state in [self.state, dict(private, private_lab=False), dict(private, isolated=True)]:
            self.assertIn("network_connected", run.blockers(state, reuse=True, private=True))

    def test_private_adapter_loss_ends_session(self):
        self.snapshot.side_effect = [dict(self.live, isolated=False, private_lab=True), self.live]
        result = run.observe(self.child, None, None, 123, control=run.ServerControl(self.control),
                             game=self.game, private=True, reuse=True)
        self.assertTrue(result["isolation_or_process_lost"])
        self.assertFalse(result["ready"])

    def test_isolation_and_ports_always_guarded(self):
        for i, change in enumerate([{"isolated": False}, {"steam": False}, {"steam_pid": 111},
                                    {"servers": [74]}, {"beacon": []}, {"game": [75]}]):
            with self.subTest(change=change):
                self.control = self.local / ("control" + str(i))
                self.child.reset_mock()
                last = self.invoke(self.live, dict(self.live, **change))
                self.assertEqual(last["phase"], "failed")
                self.assertFalse(last["ready"])
                self.child.terminate.assert_called_once()

    def test_cloud_disabled_rechecked_while_serving(self):
        self.cloud.side_effect = [True, True, True, False]
        last = self.invoke(self.live, self.live)
        self.assertTrue(last["cloud_unconfirmed"])
        self.assertFalse(last["ready"])
        self.child.terminate.assert_called_once()

    def test_timeout_without_ready(self):
        self.ready.return_value = {"ready": False}
        self.sleep.side_effect = lambda _: setattr(self, "clock", 210)
        last = self.invoke(self.live)
        self.assertTrue(last["timed_out"])
        self.assertFalse(last["ready"])
        self.child.terminate.assert_called_once()

    def test_only_exact_zero_length_index_allowed(self):
        data, rows = inventory()
        profile = self.base / "1"
        folder = profile / "49520"
        folder.mkdir(parents=True)
        index = folder / "remotecache.vdf"
        index.write_bytes(data)
        self.assertTrue(run.cache_has_no_files(profile))
        self.assertEqual(index.read_bytes(), data)
        self.assertFalse(run.zero_length_index(data, self.base / "2"))
        for src, dst in [(b'"size" "0"', b'"size" "1"'), (b'"time" "0"', b'"time" "1"'),
                         (b'"localtime" "0"', b'"localtime" "2"'), (b'"root" "2"', b'"root" "7"'),
                         (b'"remotetime" "0"', b'"remotetime" "8"'), (b'"syncstate" "2"', b'"syncstate" "0"'),
                         (b'"size"', b'"size" "0" "size"'), (b'profile.bin', b'Save0001.sav'),
                         (b'Save0001.sav', b'../file.sav'), (rows[1], b''), (b'49520', b'12345')]:
            with self.subTest(field=src[:20]):
                index.write_bytes(data.replace(src, dst, 1))
                self.assertFalse(run.cache_has_no_files(profile))
        index.write_bytes(data)
        (folder / "remote").mkdir()
        self.assertFalse(run.cache_has_no_files(profile))

    def test_local_slot_or_unexpected_file_stops_server(self):
        folder = run.profile_root(self.state) / "WillowGame/SaveData/123"
        folder.mkdir(parents=True)
        (folder / "profile.bin").write_bytes(b"synthetic")
        self.assertTrue(run.no_local_slots(self.state))
        (folder / "Save0001.sav").write_bytes(b"synthetic")
        self.assertFalse(run.no_local_slots(self.state))

    def test_child_exit_is_reported_without_relaunch(self):
        self.child.poll.return_value = self.child.returncode = 3221225477
        last = self.invoke()
        self.assertTrue(last["child_exited"])
        self.assertEqual(last["exit_code"], 3221225477)
        self.assertFalse(last["ready"])
        self.child.terminate.assert_not_called()
        self.start.assert_called_once()

    def test_preexisting_or_foreign_control_path_never_used(self):
        self.control.mkdir()
        for root in [self.control, self.base / "bad", Path("relative")]:
            with self.subTest(root=root), self.assertRaises((ValueError, FileExistsError)):
                run.launch(self.game, None, None, control_dir=root)
        self.start.assert_not_called()

    def test_crash_markers_never_expose_log_content(self):
        log = self.base / "Launch.log"
        log.write_text("Pretend private identity\nCritical: D3D initialization failed\n", encoding="utf-16")
        flags = run.failure_details(log, self.base)
        self.assertTrue(flags["graphics_error"])
        self.assertTrue(flags["crash_marker"])
        self.assertFalse(flags["steam_error"])
        self.assertNotIn("private", json.dumps(flags))


if __name__ == "__main__":
    unittest.main()
