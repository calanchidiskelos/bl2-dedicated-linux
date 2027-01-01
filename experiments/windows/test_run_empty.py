"""The Windows smoke test must refuse a normal desktop and unrelated endpoints."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from experiments.windows import run_empty as run


class HostGuards(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.docs = self.root / "Documents"
        self.docs.mkdir()
        self.game = self.root / "Steam/steamapps/common/Borderlands 2"
        self.state = dict(isolated=True, admin=False, desktop=True, steam=True,
                          steam_pid=123, steam_path=str(self.root / "Steam/steam.exe"),
                          docs=str(self.docs), servers=[], game=[], beacon=[])
        for change in (patch.object(Path, "home", return_value=self.root),
                       patch.object(run.lab, "runtime_missing", return_value=[])):
            change.start()
            self.addCleanup(change.stop)

    def test_normal_machine_never_reaches_cloud_or_launch(self):
        self.assertEqual(run.blockers(self.state), [])
        with patch.object(run, "cloud_disabled") as cloud, patch.object(run.subprocess, "Popen") as start:
            for field, value in (("isolated", False), ("isolated", None), ("admin", True),
                                 ("desktop", False), ("steam", False), ("servers", [34]),
                                 ("game", [25]), ("beacon", [25])):
                with self.subTest(field=field), patch.object(run, "snapshot", return_value=dict(self.state, **{field:value})):
                    result = run.launch(self.game, None, None)
                    self.assertFalse(result["launched"])
                    self.assertTrue(result["blockers"])
            cloud.assert_not_called()
            start.assert_not_called()

    def test_any_previous_profile_blocks(self):
        profile = self.docs / "My Games/Borderlands 2"
        profile.mkdir(parents=True)
        self.assertIn("existing_or_redirected_BL2_profile", run.blockers(self.state))
        with self.assertRaises(ValueError):
            run.profile_root(dict(self.state, docs="relative"))

    def test_cloud_flag_is_required_for_one_profile(self):
        cfg = self.root / "Steam/userdata/1/7/remote/sharedconfig.vdf"
        cfg.parent.mkdir(parents=True)
        cfg.write_bytes(b"")
        self.assertFalse(run.cloud_disabled(self.game, self.state))
        for bad in (b'"49520"{}', b'"49520"{"cloudenabled" "1"}', b'"123"{"cloudenabled" "0"}',
                    b'"49520"{"cloudenabled" "0" "cloudenabled" "1"}'):
            cfg.write_bytes(bad)
            self.assertFalse(run.cloud_disabled(self.game, self.state))
        cfg.write_bytes(b'"49520"\n{\n"cloudenabled" "0"\n}')
        self.assertTrue(run.cloud_disabled(self.game, self.state))
        self.assertFalse(run.cloud_disabled(self.game, dict(self.state, steam_path="other/steam.exe")))
        cache = self.root / "Steam/userdata/1/49520"
        cache.mkdir()
        self.assertFalse(run.cloud_disabled(self.game, self.state))
        index = cache / "remotecache.vdf"
        valid = b'"49520"\r\n{\r\n\t"ChangeNumber"\t\t"0"\n\t"ostype" "16"\n}\n'
        for sample in (b'"49520"{}', valid):
            index.write_bytes(sample)
            self.assertTrue(run.cloud_disabled(self.game, self.state))
            self.assertEqual(index.read_bytes(), sample)
        for rejected in (b'', b'"1"{}', b'"49520"{"file.sav"{}}', b'"49520"{"unknown" "0"}',
                         b'"49520"{"ostype" "1" "OSType" "2"}', b'"49520"{"ChangeNumber" "oops"}',
                         valid + valid, valid + b' ' * 4096, b'"49520"{"remote" "file.sav"}'):
            with self.subTest(index=rejected[:50]):
                index.write_bytes(rejected)
                self.assertFalse(run.cloud_disabled(self.game, self.state))
        index.write_bytes(valid)
        (cache / "remote").mkdir()
        self.assertFalse(run.cloud_disabled(self.game, self.state))
        (cache / "remote").rmdir()
        cfg.write_bytes(b'"49520"{"cloudenabled" "1"}')
        self.assertFalse(run.cloud_disabled(self.game, self.state))
        cfg.write_bytes(b'"49520"{"cloudenabled" "0"}')
        index.unlink()
        cache.rmdir()
        other = self.root / "Steam/userdata/2/7/remote/sharedconfig.vdf"
        other.parent.mkdir(parents=True)
        other.write_bytes(cfg.read_bytes())
        self.assertFalse(run.cloud_disabled(self.game, self.state))

    def test_copy_changes_only_trial_ini_and_sdk(self):
        for folder in ("WillowGame/Config", "Engine", "Gearbox", "DLC", "Documents", "Binaries/Win32"):
            (self.game / folder).mkdir(parents=True, exist_ok=True)
        (self.game / "changelist.txt").write_bytes(b"fixture")
        (self.game / run.lab.CONFIG).write_bytes(b"original")
        exe = run.lab.WIN / "Borderlands2.exe"
        (self.game / exe).write_bytes(b"dummy")
        trial = self.root / "trial"
        trial.mkdir()
        files = {run.lab.CONFIG: b"test", Path("sdk_mods/__main__.py"): b"# fixture"}
        with patch.object(run.lab, "EXE_SHA", hashlib.sha256(b"dummy").hexdigest()):
            run.copy_game(self.game, trial, files)
        self.assertEqual((self.game / run.lab.CONFIG).read_bytes(), b"original")
        self.assertFalse((self.game / "sdk_mods").exists())
        self.assertEqual((trial / run.lab.CONFIG).read_bytes(), b"test")
        self.assertFalse((self.game / exe).samefile(trial / exe))

    def test_refuses_unrelated_or_disappearing_process_and_network_change(self):
        child = Mock(pid=73)
        child.poll.return_value = None
        current = dict(self.state, servers=[73], game=[73], beacon=[73])
        for bad in (dict(servers=[77]), dict(servers=[]), dict(servers=[73, 77]), dict(isolated=False),
                    dict(beacon=[77]), dict(game=[77]), dict(steam=False), dict(steam_pid=124)):
            with patch.object(run, "snapshot", return_value=dict(current, **bad)):
                self.assertFalse(run.observe(child, None, None, 123)["ready"])

    def test_isolation_rechecked_and_only_private_child_stopped(self):
        private = self.root / "private"
        private.mkdir()
        child = Mock()
        child.poll.return_value = None
        prepared = ({}, {"args": ["server", "fixture"]})
        with patch.dict(os.environ, LOCALAPPDATA=str(private), BL2_EARLY_RETURN="1"), \
             patch.object(run, "cloud_disabled", return_value=True), \
             patch.object(run.lab, "build", return_value=prepared), \
             patch.object(run, "copy_game"), \
             patch.object(run, "snapshot", side_effect=[self.state, dict(self.state, isolated=False),
                                                       self.state, self.state]), \
             patch.object(run.subprocess, "Popen", return_value=child) as start, \
             patch.object(run, "observe", side_effect=TimeoutError):
            with self.assertRaisesRegex(ValueError, "Isolation changed"):
                run.launch(self.game, None, None)
            start.assert_not_called()
            with self.assertRaises(TimeoutError):
                run.launch(self.game, None, None)
        start.assert_called_once()
        self.assertTrue(Path(start.call_args.args[0][0]).is_relative_to(private))
        self.assertNotIn("BL2_EARLY_RETURN", start.call_args.kwargs["env"])
        child.terminate.assert_called_once_with()
        child.wait.assert_called_once_with(timeout=15)

    def test_continuous_owned_udp_intervals_reset_after_gap(self):
        child = Mock(pid=73)
        child.poll.return_value = None
        sample = dict(self.state, servers=[73], game=[73], beacon=[73])
        sequence = [sample, dict(sample, game=[]), sample, sample, sample, sample, sample]
        clock = [0]
        def tick():
            clock[0] += 2.5
            return sequence.pop(0)
        def ready(observer, log, game, beacon, *, fixed, capacity):
            self.assertEqual((fixed, capacity), (False, 1))
            return {"ready": game >= 10 and beacon >= 3}
        with patch.object(run, "snapshot", side_effect=tick), patch.object(run.time, "sleep"), \
             patch.object(run.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(run.check_empty, "check_empty", side_effect=ready) as check:
            self.assertTrue(run.observe(child, None, None, 123)["ready"])
        self.assertEqual(check.call_args.args[2:], (10.0, 15.0))
        self.assertFalse(sequence)


if __name__ == "__main__":
    unittest.main()
