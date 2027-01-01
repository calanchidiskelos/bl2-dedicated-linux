"""Synthetic lobby supervisor checks. No filesystem writes, Steam, PowerShell or game."""
from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from experiments.windows import lobby_client as menu, run_private


class MenuGuardTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(r"C:\Users\BL2Test")
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.state = dict(admin=False, desktop=True, private_lab=False, isolated=False,
                          docs=str(self.home / "Documents"), steam=True, steam_pid=41,
                          steam_path=str(menu.GAME.parent.parent.parent / "steam.exe"),
                          servers=[], game=[], beacon=[])
        self.running = self.state | dict(servers=[82], game=[82], beacon=[82])

    def test_cloud_off_requires_one_explicit_setting_for_bl2(self):
        off = b'"49520" { "CloudEnabled" "0" }'
        self.assertTrue(menu._cloud_off(off + b'"99" { "cloudenabled" "1" }'))
        for data in (b"", off * 2, off.replace(b'"0"', b'"1"'),
                     off.replace(b"}", b'"cloudenabled" "0"}'),
                     off.replace(b"49520", b"49250"), off + b" " * (4 * 1024 * 1024)):
            self.assertFalse(menu._cloud_off(data))

    def test_live_profile_reads_only_the_original_cloud_setting(self):
        root = menu.GAME.parent.parent.parent / "userdata"
        user = root / "1"
        file = MagicMock()
        stream = file.open.return_value.__enter__.return_value
        stream.read.return_value = b'"49520" { "cloudenabled" "0" }'
        with (patch.object(Path, "resolve", lambda path, **kw: path),
              patch.object(Path, "iterdir", return_value=[user]),
              patch.object(Path, "is_dir", return_value=True),
              patch.object(menu.lab, "stock", return_value=file) as stock):
            self.assertEqual(menu._steam_profile(None), user)
            stock.assert_called_once_with(user / "7/remote/sharedconfig.vdf")
            file.open.assert_called_once_with("rb")
            with self.assertRaises(ValueError):
                menu._steam_profile(root / "2")
            stream.read.return_value = b'"49520" { "cloudenabled" "1" }'
            with self.assertRaises(ValueError):
                menu._steam_profile(user)

    def test_only_own_game_and_ports_and_unchanged_steam(self):
        with patch.object(menu, "_steam_profile", return_value="lab"):
            for online in (False, True):
                live = self.running | dict(private_lab=not online)
                self.assertEqual(menu._check_state(live, online, 41, "lab", 82), "lab")
                for bad in (dict(admin=True), dict(steam=False), dict(desktop=False),
                            dict(steam_pid=42), dict(steam_path="elsewhere"), dict(docs="elsewhere"),
                            dict(private_lab=online), dict(isolated=True), dict(servers=[82, 83]),
                            dict(game=[82, 83]), dict(beacon=[83])):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        menu._check_state(live | bad, online, 41, "lab", 82)
            with self.assertRaises(ValueError):
                menu._check_state(self.state | dict(beacon=[82]), True, 41, "lab")

    def _trial(self):
        # All paths involved in overlay installation and rollback are virtual.
        control, trial = MagicMock(), MagicMock()
        control.stopping.return_value = False
        item = trial.__truediv__.return_value
        report = item.__truediv__.return_value
        report.exists.return_value = report.is_symlink.return_value = report.is_file.return_value = False
        item.stat.return_value.st_nlink = 1
        item.read_bytes.return_value = b"original"
        self.enterContext(patch.dict(menu.os.environ, {
            "LOCALAPPDATA": "dummy", "BL2_VERIFIED_LAB_FILES": "abc,def,362",
            "BL2_VERIFIED_MENU_CONFIG": "a" * 64}, clear=True))
        self.enterContext(patch.object(Path, "read_bytes", return_value=b"pass\n"))
        self.enterContext(patch.object(menu.lab, "verify_game", return_value=b"ini"))
        self.enterContext(patch.object(menu.lab, "build", return_value=(
            {menu.lab.CONFIG: b"original", menu.MAIN: b"original"}, {})))
        self.enterContext(patch.object(menu.lab, "stock", return_value=item))
        self.enterContext(patch.object(menu.base, "profile_root", return_value=self.home))
        self.enterContext(patch.object(menu.base, "reuse_copy", return_value=trial))
        self.enterContext(patch.object(menu.base, "snapshot", side_effect=AssertionError))
        self.enterContext(patch.object(menu, "_steam_profile", return_value="lab"))
        self.clock = 0
        self.enterContext(patch.object(menu.time, "monotonic", side_effect=lambda: self.clock))
        self.enterContext(patch.object(menu.time, "sleep", side_effect=lambda n: setattr(self, "clock", self.clock + n)))
        self.snapshot = self.enterContext(patch.object(run_private, "snapshot"))
        self.preflight = self.enterContext(patch.object(run_private, "environment"))
        self.slots = self.enterContext(patch.object(run_private, "lab_slots", return_value=True))
        self.launch = self.enterContext(patch.object(menu.subprocess, "Popen"))
        self.launch.return_value.pid = 82
        self.launch.return_value.poll.side_effect = lambda: 0 if self.clock >= 26 else None
        return control

    def test_full_pins_twice_then_light_runtime_checks_every_twelve_seconds(self):
        control = self._trial()
        self.snapshot.side_effect = [self.state, self.state, self.running, self.running]
        self.assertEqual(menu.run(control, True), "exited")
        self.assertEqual(self.snapshot.call_count, 4)
        expected = call(self.state, 41, pins=("abc", "def", "362"), config_hash="a" * 64)
        self.assertEqual(self.preflight.call_args_list, [expected, expected])
        self.slots.assert_called_with(self.running, "a" * 64)
        self.launch.return_value.terminate.assert_not_called()

    def test_changed_steam_during_preparation_prevents_launch(self):
        control = self._trial()
        self.snapshot.side_effect = [self.state, self.state | dict(steam_pid=43)]
        with self.assertRaisesRegex(ValueError, "environment"):
            menu.run(control, True)
        self.launch.assert_not_called()

    def test_runtime_network_change_stops_only_the_child(self):
        control = self._trial()
        self.snapshot.side_effect = [self.state, self.state, self.running | dict(private_lab=True)]
        with self.assertRaisesRegex(ValueError, "environment"):
            menu.run(control, True)
        self.assertEqual(self.clock, 12)
        self.launch.return_value.terminate.assert_called_once_with()
