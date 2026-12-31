"""Synthetic timestamps and packet lengths. No connection or SDK required."""
from unittest import TestCase
from measure import measure


class IntervalTest(TestCase):
    def setUp(self):
        self.events = [dict(admission=1, save_first="ClientApplySaveGame", hook_wall=5)]
        self.leave = [dict(admission=1, event="leaving", method=name, hook_wall=when)
                      for name, when in (("Destroyed", 9), ("Logout", 9.02))]
        self.ports = [dict(event="socket_end", number=1, last_seen_start_ns=11_200_000_000,
                           absent_end_ns=11_210_000_000)]
        self.net = [(6.99, "to", 768), (7, "to", 17), (8, "from", 768), (8, "to", 764),
                    (9, "to", 768), (10, "to", 769), (11.01, "to", 2000)]

    def result(self):
        return list(measure(self.events, self.leave, self.ports, self.net, lambda t: t + 2))

    def test_completion_precedes_exit(self):
        self.events.append(dict(admission=1, save_first="ServerItemSaveGameDataCompleted", hook_wall=7))
        row, = self.result()
        self.assertEqual(row["status"], "items_completed")
        self.assertEqual((row["client_count"], row["client_max"], row["client_764_768"]), (3, 768, 2))
        self.assertEqual(row["seconds"], 2)

    def test_early_close(self):
        row, = self.result()
        self.assertEqual(row["status"], "destroyed_first")
        self.assertEqual(row["port_close_ms"], [200, 210])
        self.assertEqual(row["logout_ms"], 20)
        self.assertEqual((row["client_count"], row["client_max"], row["client_764_768"]), (4, 769, 2))

    def test_no_exit_marker_is_not_a_failure(self):
        self.leave.clear()
        self.assertEqual(self.result(), [dict(admission=1, status="incomplete_trace")])

    def test_no_cross_admission_guess(self):
        self.ports[0]["number"] = 2
        self.events.append(dict(admission=2, save_first="ServerItemSaveGameDataCompleted", hook_wall=7))
        one, two = self.result()
        self.assertEqual(one["status"], "destroyed_first")
        self.assertNotIn("port_close_ms", one)
        self.assertEqual(two["status"], "incomplete_trace")
