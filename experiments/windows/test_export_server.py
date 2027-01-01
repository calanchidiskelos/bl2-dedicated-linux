"""Offline tests for the Windows source exporter. Requires Git on PATH."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import export_server as exporter
else:
    import export_server as exporter


class ServerExportTests(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.target = Path(private.name) / "server with spaces"

    def test_dedicated_tree_compiles_and_matches_the_profile(self):
        # A shell started from another checkout may have Git state in its env.
        with patch.dict(os.environ, GIT_DIR=str(self.target.parent / "missing.git")):
            count = exporter.export_server(self.target)
        self.assertEqual(count, 85)
        files = {f.name: f.read_bytes() for f in self.target.iterdir()}
        self.assertEqual(len(files), count)
        self.assertEqual({name for name in files if not name.endswith(".py")}, {"BL2-LAN.ps1"})
        self.assertIn(b"BL2_SELECTION_RECOVERY", files["guest_travel.py"])
        self.assertIn(b"GT_EXTRA_EXIT", files["guest_travel.py"])
        self.assertIn(b"2688M", files["lab.py"])  # Unaltered round50, no limits.patch.
        self.assertNotIn("guest_peer.py", files)
        for name, data in files.items():
            self.assertNotIn(b"\r\n", data, name)
            if name.endswith(".py"):
                compile(data, name, "exec")

    def test_existing_directory_is_untouched(self):
        self.target.mkdir()
        marker = self.target / "keep"
        marker.write_bytes(b"original")
        with self.assertRaises(ValueError):
            exporter.export_server(self.target)
        self.assertEqual(list(self.target.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"original")

    def test_rejects_bad_patch_hashes_before_running_git(self):
        base = exporter._exporter("round50")
        diag = exporter._exporter("diagnosi50")
        with patch("subprocess.run") as run:
            with patch.object(base, "PATCH_SHA256", "0" * 64):
                with self.assertRaisesRegex(ValueError, "Unexpected round50"):
                    base.prepare(exporter.ROOT, self.target)
            with patch.dict(diag.PATCHES, server="0" * 64):
                with self.assertRaisesRegex(ValueError, "Unexpected server"):
                    diag.apply(self.target, "server")
            run.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_missing_git_leaves_no_partial_export(self):
        with patch.object(exporter.shutil, "which", return_value=None):
            with self.assertRaisesRegex(FileNotFoundError, "Git"):
                exporter.export_server(self.target)
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_silently_skipped_server_patch_cannot_pass_verification(self):
        base = exporter._exporter("round50")
        diag = exporter._exporter("diagnosi50")
        with patch.object(diag, "apply"), patch.object(exporter, "_exporter", side_effect=[base, diag]):
            with self.assertRaisesRegex(ValueError, "Source mismatch"):
                exporter.export_server(self.target)
        self.assertEqual(list(self.target.parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
