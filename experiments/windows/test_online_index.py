"""Synthetic checks of the online index and private session monitor."""
import hashlib
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from experiments.windows.run_private import attested_index, lab_slots, session_diagnostic, session_sample
from test_serve import inventory


class PrivateSampleTests(unittest.TestCase):
    def test_exact_menu_config_only_with_explicit_pin_and_no_slots(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "WillowGame/SaveData/123"
            folder.mkdir(parents=True)
            (folder / "profile.bin").write_bytes(b"x" * 362)
            cfg = folder / "bifrostcfg"
            cfg.write_bytes(b"abcde")
            digest = hashlib.sha256(cfg.read_bytes()).hexdigest()
            with patch("experiments.windows.run_private.base.profile_root", return_value=root):
                self.assertFalse(lab_slots({}))
                self.assertTrue(lab_slots({}, digest))
                self.assertFalse(lab_slots({}, "0" * 64))
                cfg.write_bytes(b"abcdE")
                self.assertFalse(lab_slots({}, digest))
                cfg.write_bytes(b"abcde")
                (folder / "save0001.sav").write_bytes(b"")
                self.assertFalse(lab_slots({}, digest))

    row = dict(t=6.5, wall=100.25, status="active", state=3, confirmed=True)

    def test_expiry_uses_producer_clock_even_on_first_read(self):
        cursor, fresh, live = session_sample([self.row], 110.25)
        self.assertTrue(fresh and live)
        for now in (100, 110.251, 300):
            for prior in (None, cursor):
                self.assertEqual(session_sample([self.row], now, prior), (cursor, False, False))
        self.assertEqual(session_sample([], 120, cursor), (cursor, False, False))
        later = self.row | dict(t=12, wall=120)
        self.assertEqual(session_sample([self.row, later], 121, cursor), ((12, 120), True, True))

    def test_only_confirmed_in_progress_counts(self):
        for changes in (dict(status="absent"), dict(confirmed=False), dict(confirmed=1),
                        *(dict(state=v) for v in (None, 0, 1, 2, 3.0, "3", 4, 5))):
            self.assertEqual(session_sample([self.row | changes], 101)[1:], (True, False))

    def test_menu_pending_is_distinct_from_no_session_and_cannot_authorize_join(self):
        indicators = dict(sessions=1, named=True, linked=True, name_match=True, linked_state=1)
        seen = self.row | dict(state=0, current_state=0, cached_state=1, readback=True,
                               confirmed=False, indicators=indicators)
        self.assertEqual(session_diagnostic(seen), {"state_mismatch": True, "named_pending": True})
        self.assertFalse(session_sample([seen], 101)[2])
        for key in indicators:
            missing = {k: v for k, v in indicators.items() if k != key}
            self.assertEqual(session_diagnostic(seen | dict(indicators=missing)), {"state_mismatch": True})
        self.assertEqual(session_diagnostic(seen | dict(cached_state=0, indicators={})), {"no_session": True})
        self.assertEqual(session_diagnostic(seen | dict(readback=False)), {})
        for value in (False, None, "1", 1.0, 7):
            self.assertEqual(session_diagnostic(seen | dict(cached_state=value)), {"unknown_state": True})

    def test_regression_in_one_read_or_between_reads(self):
        cursor = session_sample([self.row], 101)[0]
        for t, wall in ((5, 103), (6.5, 103), (10, 99), (10, 100.25)):
            newer = self.row | dict(t=t, wall=wall)
            for rows, prior in (([self.row, newer], None), ([newer], cursor)):
                with self.assertRaises(ValueError):
                    session_sample(rows, 104, prior)

    def test_bad_timestamps(self):
        for name in ("t", "wall"):
            for invalid in (None, "1", True, -1, float("inf"), float("nan")):
                with self.assertRaises(ValueError):
                    session_sample([self.row | {name: invalid}], 110)


class OnlineIndexTests(unittest.TestCase):
    def test_pins_are_additional_to_strict_character_checks(self):
        profile = b"x" * 357
        digest = hashlib.sha1(profile).hexdigest().encode()
        data = (inventory()[0].replace(b'"size" "0"', b'"size" "357"', 1)
                .replace(b'"localtime" "0"', b'"localtime" "125"', 1)
                .replace(b'"time" "0"', b'"time" "123"', 1)
                .replace(b'"remotetime" "0"', b'"remotetime" "120"', 1)
                .replace(b'"sha" ""', b'"sha" "' + digest + b'"', 1)
                .replace(b'"syncstate" "2"', b'"syncstate" "4"', 1))

        def pins(index):
            return hashlib.sha256(index).hexdigest(), hashlib.sha256(profile).hexdigest()

        def run(index, profile=profile, stamp=125, pair=None):
            return attested_index(index, Path("1"), profile, stamp, pair or pins(index))

        self.assertTrue(run(data))
        cold = data.replace(b'"remotetime" "120"', b'"remotetime" "0"', 1)
        self.assertTrue(run(cold, pair=pins(cold) + ("cold",)))
        self.assertFalse(run(cold))
        self.assertFalse(run(data, pair=pins(data) + ("cold",)))
        menu = profile + b"abcde"
        newer = data.replace(b'"357"', b'"362"').replace(digest, hashlib.sha1(menu).hexdigest().encode())
        def verify(index, extra=("362",)):
            approved = (hashlib.sha256(index).hexdigest(), hashlib.sha256(menu).hexdigest()) + extra
            return run(index, profile=menu, pair=approved)
        self.assertTrue(verify(newer))
        self.assertFalse(verify(newer, ()))
        self.assertFalse(verify(newer.replace(b'"362"', b'"357"')))
        self.assertFalse(verify(newer.replace(b'"size" "0"', b'"size" "362"', 1)))
        self.assertFalse(run(data, stamp=124))
        self.assertFalse(run(data, profile=b"a" * 357))
        self.assertFalse(run(data, pair=pins(data + b" ")))
        for old, new in ((b'"size" "0"', b'"size" "2"'), (b'"remotetime" "0"', b'"remotetime" "4"'),
                         (b'"remotetime" "120"', b'"remotetime" "127"'),
                         (b'"localtime" "0"', b'"localtime" "4"'), (b"Save0001.sav", b"Any.sav")):
            self.assertFalse(run(data.replace(old, new, 1)))
