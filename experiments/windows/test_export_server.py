"""Offline tests for the Windows source exporter."""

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
        with patch.dict(os.environ, PATH=""), patch("subprocess.run") as run:
            count = exporter.export_server(self.target)
        run.assert_not_called()
        files = {f.name: f.read_bytes() for f in self.target.iterdir()}
        self.assertEqual(len(files), count)
        self.assertEqual(set(files), set(exporter.SOURCES + exporter.TESTS))
        self.assertIn(b"BL2_SELECTION_RECOVERY", files["guest_travel.py"])
        self.assertIn(b"GT_EXTRA_EXIT", files["guest_travel.py"])
        for name, data in files.items():
            self.assertNotIn(b"\r\n", data, name)
            compile(data, name, "exec")

    def test_existing_directory_is_untouched(self):
        self.target.mkdir()
        marker = self.target / "keep"
        marker.write_bytes(b"original")
        with self.assertRaises(ValueError):
            exporter.export_server(self.target)
        self.assertEqual(list(self.target.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"original")

    def _checkout(self):
        checkout = self.target.parent / "source"
        checkout.mkdir()
        for name, data in exporter.verified_sources().items():
            (checkout / name).write_bytes(data.replace(b"\n", b"\r\n"))
        return checkout

    def test_clean_checkout_and_no_unlisted_files(self):
        source = self._checkout()
        (source / "private.sav").write_bytes(b"private")
        (source / "test_local.py").write_bytes(b"private")
        with patch.object(exporter, "ROOT", source):
            exporter.export_server(self.target)
        self.assertFalse((self.target / "private.sav").exists())
        self.assertFalse((self.target / "test_local.py").exists())
        self.assertEqual((self.target / "sensor.py").read_bytes(),
                         exporter.verified_sources()["sensor.py"])

    def test_missing_source_leaves_no_partial_export(self):
        source = self._checkout()
        (source / "guest_travel.py").unlink()
        with patch.object(exporter, "ROOT", source), self.assertRaisesRegex(ValueError, "guest_travel"):
            exporter.export_server(self.target)
        self.assertEqual(list(self.target.parent.iterdir()), [source])

    def test_modified_source_rejected_before_publication(self):
        source = self._checkout()
        (source / "sensor.py").write_bytes(b"changed")
        with patch.object(exporter, "ROOT", source), self.assertRaisesRegex(ValueError, "Source mismatch"):
            exporter.export_server(self.target)
        self.assertEqual(list(self.target.parent.iterdir()), [source])


if __name__ == "__main__":
    unittest.main()
