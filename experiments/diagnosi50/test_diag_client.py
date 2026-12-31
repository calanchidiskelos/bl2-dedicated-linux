"""Synthetic-only tests for the timestamped, private BL2 transport."""
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import diag_client as client


class ClientDiagnostics(unittest.TestCase):
    def setUp(self):
        self.ns = 1_000_000_000
        self.ports = {14001: 250133, 40234: 250134}
        self.output = io.StringIO()
        for item in (patch('sys.stdout', self.output),
                     patch.object(client.time, 'monotonic_ns', side_effect=lambda: self.ns),
                     patch.object(client.time, 'monotonic', side_effect=lambda: self.ns/1e9),
                     patch.object(client, 'local_ports', side_effect=lambda *a, **k: self.ports.copy()),
                     patch.object(client.socket, 'socket')):
            self.addCleanup(item.stop)
            item.start()

    def rows(self, event):
        return [r for r in map(json.loads, self.output.getvalue().splitlines()) if r['event'] == event]

    def test_silence_then_port_disappearance(self):
        session = client.Session(False)
        session.accept((client.LOOP, 40234), 1)
        session.traffic.note('from_client', 17)
        session.sent = session.received = 1
        session.last_send = 1
        for second in (2, 3):
            self.ns = second * 1_000_000_000
            self.assertTrue(session.active(second))
        quiet, = self.rows('client_silent')
        self.assertEqual(quiet['mono_ns'], 2_000_000_000)
        self.assertEqual(quiet['traffic']['last_present_ns'], quiet['mono_ns'])
        self.ns += 300_000_000
        del self.ports[40234]
        self.assertTrue(session.active(3.3))
        closed, = self.rows('port_closed')
        sample = closed['traffic']
        self.assertEqual(sample['status'], 'missing')
        self.assertEqual(sample['last_present_ns'], 3_000_000_000)
        self.assertEqual(sample['first_absent_ns'], closed['mono_ns'])
        self.assertEqual(sample['from_client'], dict(last_ns=1_000_000_000, size=17, count=1))
        self.assertEqual(closed['wall'], 3.3)

    def test_handoff_freezes_previous_counts(self):
        session = client.Session(False)
        self.assertTrue(session.accept((client.LOOP, 40234), 1))
        session.sent = session.received = 1
        session.traffic.note('to_peer', 55)
        self.ports = {40235: 250135}
        self.ns += 40_000_000
        self.assertTrue(session.accept((client.LOOP, 40235), 1.04))
        old = self.rows('handoff')[0]['traffic']
        self.assertEqual((old['leg'], old['number'], old['status']), (0, 1, 'missing'))
        self.assertEqual(old['to_peer']['count'], 1)
        new = session.traffic.snapshot()
        self.assertEqual((new['leg'], new['number'], new['status']), (1, 2, 'present'))
        self.assertEqual(new['to_peer']['count'], 0)
        self.ports = {40236: 250136}
        session.used.add(1)
        session.manual = True
        self.assertTrue(session.accept((client.LOOP, 40236), 1.05))
        self.assertFalse(self.rows('manual_game')[0]['traffic']['manual'])
        self.assertTrue(session.traffic.snapshot()['manual'])

    def test_pacer_records_only_successful_sends(self):
        session = client.Session(False, trial=SimpleNamespace(selection_recovery=True), paced_guest=True)
        self.assertTrue(session.accept((client.LOOP, 40234), 1))
        game = MagicMock()
        game.sendto.side_effect = [BlockingIOError(), None]
        session.pacer.append(b'a', 1)
        session.pacer.append(b'bb', 1)
        session.pacer.pump(game, 5)
        self.assertEqual(session.traffic.snapshot()['to_client']['count'], 0)
        self.ns += 10_000_000
        session.pacer.pump(game, 5)
        self.assertEqual(session.traffic.snapshot()['to_client'], dict(count=1, last_ns=self.ns, size=2))
        self.ports[40234] = 250137
        self.ns += 10_000_000
        session.pacer.append(b'ccc', 1)
        session.pacer.pump(game, 5)
        self.assertEqual(session.traffic.status, 'replaced')
        self.assertEqual(session.traffic.first_absent_ns, self.ns)
        self.assertEqual(game.sendto.call_count, 2)

    def test_transfer_metadata_and_eof_never_log_identifiers(self):
        session = client.Session(False)
        game, conn, beacon = MagicMock(), MagicMock(), MagicMock()
        beacon.recvfrom.return_value = b'lan', (client.LOOP, 14001)
        game.recvfrom.return_value = b'SYNTHETIC_CLIENT', (client.LOOP, 40234)
        response = client.frame(0, b'SYNTHETIC_PEER')
        conn.recv.side_effect = [client.frame(client.LAN, b'reply'), response[:2], response[2:], b'']
        ready = iter([beacon, conn, game, conn, conn, conn])
        def watch(*_):
            self.ns += 10_000_000
            return [next(ready)], [], []
        with patch.object(client.select, 'select', side_effect=watch):
            result = client.relay(conn, beacon, game, {client.LOOP}, session, 80)
        self.assertEqual(result, 'server_closed')
        eof, = self.rows('server_eof')
        self.assertEqual(eof['mono_ns'], 1_060_000_000)
        for key in ('from_client', 'to_peer'):
            self.assertEqual(eof['traffic'][key], dict(last_ns=1_030_000_000, count=1, size=16))
        for key in ('from_peer', 'to_client'):
            self.assertEqual(eof['traffic'][key], dict(last_ns=1_050_000_000, count=1, size=14))
        for token in ('SYNTHETIC', '40234', '250134', '127.0.0.1'):
            self.assertNotIn(token, self.output.getvalue())


if __name__ == '__main__':
    unittest.main()
