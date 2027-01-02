"""Verify the bundled server-only WSG and its projected campaign."""
import hashlib
import json
from pathlib import Path
import unittest

from campaign import fields
from experiments.windows import compose
from read_wsg import decode_wsg


REFERENCE = Path(__file__).resolve().parents[2] / "input" / "Save0003.sav"
FILE_SHA256 = "d261066b432f697f6729ff6c39d349acea29f23795eacf8507bd69d2d42b50ed"
PROJECTION_SHA256 = "86fc33c5ec9ed176fcc75d1660cedbe10cda491a81302e4a0d824087c77ec76e"


class ServerSeedTests(unittest.TestCase):
    def test_exact_distributed_wsg(self):
        self.assertEqual(REFERENCE.resolve(strict=True), REFERENCE)
        self.assertTrue(REFERENCE.is_file())
        self.assertEqual(REFERENCE.stat().st_size, 20176)
        data = REFERENCE.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), FILE_SHA256)
        self.assertTrue(decode_wsg(data))

    def test_only_server_fields_and_one_populated_journal(self):
        root = fields(decode_wsg(REFERENCE.read_bytes()),
                      schema={2: 0, 7: 0, 16: 2, 17: 2, 18: 2, 49: 0})
        self.assertEqual(set(root), {2, 7, 16, 17, 18, 49})
        self.assertEqual((root[2], root[7], root[49]), ([50], [2], [2]))
        self.assertEqual(len(root[16]), 73)
        self.assertEqual(root[17], [b"Sanctuary"])
        self.assertEqual(len(root[18]), 3)
        self.assertEqual(root[18][:2], [b"", b""])
        journal = fields(root[18][2], schema={3: 2})
        self.assertEqual(len(journal[3]), 287)
        schema = {1: 2, 2: 0, 3: 0, 4: 0, 5: 2, 6: 0, 7: 2, 8: 0, 10: 0, 11: 0}
        for row in journal[3]:
            mission = fields(row, schema=schema)
            self.assertEqual(set(mission) - {7}, set(schema) - {7})
            self.assertTrue(all(len(values) == 1 for values in mission.values()))
            self.assertEqual(mission[2], [4])

    def test_reference_matches_the_expected_world(self):
        seed, stations = compose.reference(REFERENCE)
        self.assertEqual((seed["level"], seed["mode"], seed["active"]), (50, 2, None))
        self.assertIs(seed["complete"], True)
        self.assertEqual(len(seed["missions"]), 287)
        self.assertEqual(len(stations), 73)
        self.assertTrue({"Interlude", "Sanctuary"}.issubset(stations))
        # Pin the order, objectives, progress and station names independently
        # of the file encoding and of any future change in the reader.
        world = json.dumps((seed, stations), sort_keys=True, separators=(",", ":")).encode("ascii")
        self.assertEqual(hashlib.sha256(world).hexdigest(), PROJECTION_SHA256)
