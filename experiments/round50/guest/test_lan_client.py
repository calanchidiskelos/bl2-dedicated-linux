"""No live game, namespace, network or filesystem state required."""
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import json
import struct
import unittest
from unittest.mock import MagicMock, call, patch

import lan_client as client


def socket_mock():
    sock = MagicMock()
    sock.__enter__.return_value = sock
    return sock


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.emit = self.mock('emit')
        self.mock('os.getuid', return_value=1000)
        self.mock('os.geteuid', return_value=1000)
        self.sockets = self.mock('socket.socket')
        self.game, self.beacon, self.conn, self.reply = [socket_mock() for _ in range(4)]
        self.sockets.side_effect = [self.game, self.beacon, self.conn, self.reply]
        self.rows = {14001: 100, 40000: 101}
        self.ports = self.mock('local_ports', side_effect=lambda *keys, **kw: {
            port: self.rows[port] for port in keys if port in self.rows})

    def mock(self, name, **kwargs):
        target = patch('lan_client.' + name, **kwargs)
        self.addCleanup(target.stop)
        return target.start()

    def test_namespace_rejects_mismatch_and_host(self):
        self.mock('os.stat', return_value=SimpleNamespace(st_ino=12))
        names = self.mock('socket.if_nameindex', return_value=[(1, 'lo')])
        self.assertEqual({'127.0.0.1'}, client.guest_ips(10, 12))
        for values in [(12, 12), (10, 22), (0, 12)]:
            with self.assertRaises(ValueError):
                client.guest_ips(*values)
        names.return_value = [(1, 'lo'), (2, 'eth0')]
        with self.assertRaises(ValueError):
            client.guest_ips(10, 12)
        self.sockets.assert_not_called()

    def test_private_tap_only(self):
        self.mock('os.stat', return_value=SimpleNamespace(st_ino=12))
        self.mock('socket.if_nameindex', return_value=[(1, 'lo'), (2, 'tap0')])
        ioctl = self.mock('fcntl.ioctl', return_value=bytes(20) + bytes([10, 0, 2, 100]))
        self.assertEqual({client.LOOP, '10.0.2.100'}, client.guest_ips(10, 12))
        ioctl.return_value = bytes(20) + bytes([192, 168, 0, 1])
        with self.assertRaises(ValueError):
            client.guest_ips(10, 12)

    def test_check_binds_only_private_addresses(self):
        self.mock('guest_ips', return_value={client.LOOP})
        client.run(SimpleNamespace(host_net=2, guest_net=3, check=True))
        self.game.bind.assert_called_once_with(('127.0.0.1', 7777))
        self.beacon.bind.assert_called_once_with(('255.255.255.255', 14001))
        self.beacon.setsockopt.assert_called_once_with(client.socket.SOL_SOCKET,
                                                       client.socket.SO_REUSEADDR, 1)
        self.conn.connect.assert_not_called()

    def test_private_handshake_and_credentials(self):
        folder = SimpleNamespace(st_mode=0o40700, st_uid=1000)
        self.mock('os.open', return_value=20)
        self.mock('os.close')
        self.mock('os.fstat', return_value=folder)
        self.mock('os.stat', return_value=SimpleNamespace(st_mode=0o140700, st_uid=1000))
        path = Path('/run/bl2-peer/guest.sock')
        self.conn.getsockopt.return_value = struct.pack('3i', 1, 1000, 1000)
        self.conn.recv.side_effect = [b'BL2', b'LAN01', b'WRONG001']
        client.connect(self.conn, path)
        self.conn.connect.assert_called_once_with('/proc/self/fd/20/guest.sock')
        with self.assertRaisesRegex(ValueError, 'marker'):
            client.connect(self.conn, path)
        self.conn.getsockopt.return_value = struct.pack('3i', 1, 2000, 1000)
        with self.assertRaisesRegex(ValueError, 'peer'):
            client.connect(self.conn, path)
        folder.st_mode = 0o40755
        with self.assertRaisesRegex(ValueError, 'socket'):
            client.connect(self.conn, path)

    def test_fragmented_frames_and_invalid_lengths(self):
        buf = bytearray(b'\x80')
        self.assertEqual([], list(client.frames(buf)))
        buf.extend(b'\x03ab')
        self.assertEqual([], list(client.frames(buf)))
        buf.extend(b'c\x00\x01d')
        self.assertEqual([(client.LAN, b'abc'), (0, b'd')], list(client.frames(buf)))
        self.assertEqual(bytearray(), buf)
        for size in (0, 4097, 0x8000, 0x9001):
            with self.assertRaises(ValueError):
                list(client.frames(bytearray(size.to_bytes(2, 'big'))))

    def test_roundtrip(self):
        # Both transitions reuse one stream and one fixed local game endpoint.
        self.sockets.side_effect = [self.reply]
        self.beacon.recvfrom.side_effect = [
            (b'ignore', ('10.0.2.2', 14001)),
            (b'lan', ('10.0.2.100', 14001))]
        self.conn.recv.side_effect = [
            b'\x80\x01s', b'\x00\x01A\x00',
            b'\x01X\x00\x01B', b'\x00\x01C', b'']
        self.game.recvfrom.side_effect = [
            (b'a', (client.LOOP, 40000)), (b'b', (client.LOOP, 40001)),
            (b'c', (client.LOOP, 40002))]

        def events():
            yield self.beacon
            yield self.beacon
            yield self.conn
            yield self.game
            yield self.conn
            self.rows = {40001: 102}
            yield self.game
            yield self.conn
            self.rows = {40002: 103}
            yield self.game
            yield self.conn
            yield self.conn
        order = events()
        self.mock('select.select', side_effect=lambda *args: ([next(order)], [], []))
        self.mock('time.monotonic', return_value=10)
        session = client.Session(False)
        result = client.relay(self.conn, self.beacon, self.game,
                              {client.LOOP, '10.0.2.100'}, session, 100)
        self.assertEqual('server_closed', result)
        self.beacon.close.assert_called_once()
        self.reply.bind.assert_called_once_with((client.LOOP, 0))
        self.reply.sendto.assert_called_once_with(b's', (client.LOOP, 14001))
        self.assertEqual([call(b'\x80\x03lan'), call(b'\x00\x01a'), call(b'\x00\x01b'),
                          call(b'\x00\x01c')], self.conn.sendall.call_args_list)
        self.assertEqual([call(b'A', (client.LOOP, 40000)), call(b'B', (client.LOOP, 40001)),
                          call(b'C', (client.LOOP, 40002))], self.game.sendto.call_args_list)
        self.assertEqual((2, 3, 3, 1), (session.changes, session.sent,
                                       session.received, session.dropped))
        self.rows.clear()
        self.assertFalse(session.active(11))  # Close promptly for optional server recovery.

    def test_handoff_requires_bidirectional_traffic_and_absent_old_port(self):
        trial = client.Session(False)
        self.rows.update({40001: 102, 7777: 55})
        for addr in [('10.0.2.100', 40000), (client.LOOP, 7777), (client.LOOP, 14001),
                     (client.LOOP, 40002)]:
            self.assertFalse(trial.accept(addr, 0))
        self.assertTrue(trial.accept((client.LOOP, 40000), 0))
        trial.sent = 1
        self.assertFalse(trial.accept((client.LOOP, 40001), 2))
        trial.received = 1
        self.assertFalse(trial.accept((client.LOOP, 40001), 2))
        del self.rows[40000]
        self.assertTrue(trial.active(4))
        self.assertTrue(trial.absent)
        self.assertTrue(trial.accept((client.LOOP, 40001), 5))
        self.rows = {40002: 103}
        self.assertFalse(trial.accept((client.LOOP, 40002), 6))
        trial.sent = trial.received = 2
        self.assertFalse(trial.accept((client.LOOP, 40002), 40))

    def test_slow_load_still_requires_two_way_and_stops_at_120(self):
        trial = client.Session(False, slow_load=True)
        self.assertFalse(trial.can_change(70))
        trial.sent = 1
        self.assertFalse(trial.can_change(70))
        trial.received = 1
        self.assertTrue(trial.can_change(119))
        self.assertFalse(trial.can_change(120))
        trial.changes = 2
        self.assertFalse(trial.can_change(80))

    def test_recovery_disables_handoffs(self):
        trial = client.Session(True)
        self.assertTrue(trial.accept((client.LOOP, 40000), 0))
        trial.sent = trial.received = 1
        self.rows = {40001: 102}
        self.assertFalse(trial.accept((client.LOOP, 40001), 1))
        self.assertFalse(trial.active(1))

    def test_trial_rejoins_each_leg_only_after_search(self):
        trial = MagicMock()
        trial.read.side_effect = ['wait', 'ready', 'ready']
        session = client.Session(False, trial=trial)
        first, second = socket_mock(), socket_mock()
        self.sockets.side_effect = [self.reply, first, self.reply, second, self.reply]
        for sock in (self.beacon, first, second):
            sock.recvfrom.return_value = b'lan', (client.LOOP, 14001)
        answer = client.frame(client.LAN, b's')
        data = client.frame(0, b'c')
        self.conn.recv.side_effect = [answer, data, data, answer, data, data, answer, data, b'']
        self.game.recvfrom.side_effect = [
            (b'a', (client.LOOP, port)) for port in
            (40000, 40001, 40002, 40002, 40001, 40002, 40003, 40004)]
        clock = self.mock('time.monotonic', return_value=0)

        def events():
            yield [self.beacon]
            yield [self.conn]
            yield [self.game]
            yield [self.conn]
            self.rows = {40001: 102}
            yield [self.game]
            yield [self.conn]
            self.rows = {14001: 103, 40002: 104}
            clock.return_value += 1
            yield []
            clock.return_value += 1
            yield [self.game]  # No signal yet.
            yield [first]
            yield [self.conn, self.game]  # Already queued at reply, not a join.
            self.rows[40001] = 108
            yield [self.game]  # Old port.
            del self.rows[40001]
            yield [self.game]
            yield [self.conn]
            self.rows = {40003: 105}
            yield [self.game]
            yield [self.conn]
            self.rows = {14001: 106, 40004: 107}
            clock.return_value += 1
            yield []
            yield [second]
            yield [self.conn]
            yield [self.game]
            yield [self.conn]
            yield [self.conn]

        order = events()
        def select_ready(readers, *args):
            ready = next(order)
            self.assertTrue(all(sock in readers for sock in ready))
            return ready, [], []
        self.mock('select.select', side_effect=select_ready)
        result = client.relay(self.conn, self.beacon, self.game, {client.LOOP}, session, 1600)
        self.assertEqual('server_closed', result)
        self.assertEqual((2, 5, 5, 3), (session.changes, session.sent,
                                       session.received, session.dropped))
        self.assertEqual({1, 2}, session.used)
        self.assertEqual(3, self.reply.sendto.call_count)
        self.assertEqual([call(1), call(1), call(2)], trial.read.call_args_list)
        for sock in (first, second):
            sock.bind.assert_called_once_with(client.SEARCH)
            sock.close.assert_called_once()

    def test_trial_expiry_and_stable_exit(self):
        for status in ('stable', 'wait'):
            trial = MagicMock()
            trial.read.return_value = status
            session = client.Session(False, trial=trial)
            session.changes = 2
            session.peer = (44001, 100)
            session.sent = session.received = 1
            self.assertEqual(status == 'wait', session.active(5))
            self.assertFalse(session.active(80))
            self.assertFalse(session.manual)
        with self.assertRaises(ValueError):
            client.Session(True, trial=trial)

    def test_selection_recovery_requires_explicit_trial(self):
        base = ['--host-net', '10', '--guest-net', '12']
        trial = ['--resume-trial', '/private/observer/guest_travel.jsonl']
        flag = ['--selection-recovery']
        for invalid in [flag, ['--recovery'] + flag, trial + ['--selection-rec'],
                        trial + flag + ['--recovery']]:
            with patch('sys.stderr', new=StringIO()), self.assertRaises(SystemExit):
                client.parse_options(base + invalid)
        self.assertFalse(client.parse_options(base + trial).selection_recovery)
        self.assertTrue(client.parse_options(base + trial + flag).selection_recovery)

    def test_pacing_is_opt_in_for_selection_only(self):
        base = ['--host-net', '10', '--guest-net', '12']
        trial = ['--resume-trial', '/private/observer/guest_travel.jsonl']
        selection = trial + ['--selection-recovery']
        for invalid in [[], trial, ['--recovery'], selection + ['--check']]:
            with patch('sys.stderr', new=StringIO()), self.assertRaises(SystemExit):
                client.parse_options(base + invalid + ['--paced-guest'])
        self.assertFalse(client.parse_options(base + selection).paced_guest)
        self.assertTrue(client.parse_options(base + selection + ['--paced-guest']).paced_guest)
        with self.assertRaises(ValueError):
            client.Session(False, trial=SimpleNamespace(selection_recovery=False), paced_guest=True)

    def paced_session(self):
        self.clock = self.mock('time.monotonic', return_value=0)
        trial = SimpleNamespace(selection_recovery=True)
        session = client.Session(False, trial=trial, paced_guest=True)
        session.peer = (40000, 101)
        return session

    def test_pacing_fifo_and_stop(self):
        session = self.paced_session()
        session.peer = None
        self.sockets.side_effect = [self.reply]
        self.beacon.recvfrom.return_value = b'lan', (client.LOOP, 14001)
        burst = b''.join(client.frame(0, bytes([n])) for n in range(5))
        self.conn.recv.side_effect = [client.frame(client.LAN, b's'), burst, b'']
        self.game.recvfrom.side_effect = [(b'a', (client.LOOP, 40000)),
                                          (b'b', (client.LOOP, 40000))]
        events = iter([(self.beacon, 0), (self.conn, 0), (self.game, 0),
                       (self.conn, 0), (self.game, .001), (None, .005),
                       (None, .2), (self.conn, .21)])
        def watch(readers, *args):
            ready, self.clock.return_value = next(events)
            return ([ready] if ready is not None else [], [], [])
        self.mock('select.select', side_effect=watch)
        result = client.relay(self.conn, self.beacon, self.game, {client.LOOP}, session, 1600)
        self.assertEqual('server_closed', result)
        self.game.setblocking.assert_called_once_with(False)
        self.assertEqual([call(bytes([n]), (client.LOOP, 40000)) for n in range(3)],
                         self.game.sendto.call_args_list)
        self.assertEqual((session.pacer.peak, session.sent, session.received), (5, 2, 3))
        self.assertEqual(session.discards, {'0/automatic/pace_stop': 2})
        self.assertFalse(session.pacer.queue)
        self.reply.sendto.assert_called_once_with(b's', (client.LOOP, 14001))

    def test_pacing_limit_expiry_and_backpressure(self):
        session = self.paced_session()
        p = session.pacer
        for _ in range(p.LIMIT + 1):
            p.append(b'old', 0)
        self.assertEqual(p.peak, p.LIMIT)
        self.assertEqual(session.dropped, 1)
        def full(port, sample):
            sample.rx_level = p.HIGH
            return self.rows
        self.ports.side_effect = full
        p.pump(self.game, 10)
        self.assertEqual(p.pressure, 1)
        self.assertEqual(p.wait(0), .005)
        self.clock.return_value = p.TTL
        p.pump(self.game, 10)
        self.assertFalse(p.queue)
        self.assertEqual(session.dropped, p.LIMIT+1)
        self.clock.return_value = 10
        p.append(b'late', 9)
        p.pump(self.game, 10)
        self.assertFalse(p.queue)
        self.game.sendto.assert_not_called()

    def test_pacing_does_not_follow_new_inode_or_port(self):
        session = self.paced_session()
        p = session.pacer
        p.append(b'old', 0)
        self.rows = {40000: 102}
        p.pump(self.game, 10)
        self.assertFalse(p.queue)
        self.assertEqual(session.dropped, 1)
        self.rows = {40001: 103}
        session.sent = session.received = 1
        p.append(b'old', 0)
        self.assertTrue(session.accept((client.LOOP, 40001), 1))
        self.assertFalse(p.queue)
        p.pump(self.game, 10)
        self.game.sendto.assert_not_called()
        p.append(b'once', 0)
        self.game.sendto.side_effect = BlockingIOError
        p.pump(self.game, 10)
        self.clock.return_value = 1
        p.pump(self.game, 10)
        self.game.sendto.assert_called_once_with(b'once', (client.LOOP, 40001))
        self.assertEqual(session.dropped, 3)
        self.assertFalse(p.queue)

    def test_verified_selection_evidence_is_exclusive(self):
        self.mock('Path.lstat', return_value=SimpleNamespace(st_mode=0o40700, st_uid=1000))
        self.mock('os.open', return_value=10)
        self.mock('os.fstat', return_value=SimpleNamespace(
            st_dev=1, st_ino=12, st_mode=0o100600, st_uid=1000, st_size=50))
        fake = self.mock('os.fdopen').return_value.__enter__.return_value
        path = Path('/private/observer/guest_travel.jsonl')
        marker = dict(event='manual_ready', leg=1, verified=True, local=0, players=0,
                      world='sanctuaryair_p', game_state=2, gri_state=2, selection_verified=True)
        def verify(row, selection=True):
            fake.read.return_value = b'{"event":"registered"}\n'
            observer = client.Trial(path, selection_recovery=selection)
            fake.read.return_value += json.dumps(row).encode() + b'\n'
            return observer.read(row['leg'])
        self.assertEqual('ready', verify(marker))
        self.assertEqual('ready', verify(dict(marker, leg=2, world='interlude_p')))
        legacy = dict(marker, game_state=4, gri_state=4, selection_verified=False)
        self.assertEqual('ready', verify(legacy, False))
        with self.assertRaises(ValueError):
            verify(marker, False)
        for key in ('game_state', 'gri_state', 'verified', 'selection_verified'):
            with self.assertRaises(ValueError):
                verify({k: v for k, v in marker.items() if k != key})
        for change in (dict(selection_verified=1), dict(selection_verified=False),
                       dict(game_state=4), dict(gri_state=4), dict(game_state=4, gri_state=4),
                       dict(game_state=2.0), dict(gri_state='2'), dict(world='interlude_p'),
                       dict(players=1), dict(local=1), dict(verified=False)):
            with self.assertRaises(ValueError):
                verify(dict(marker, **change))

    def test_selection_load_gap_keeps_stream_and_deadline(self):
        trial = SimpleNamespace(selection_recovery=True)
        session = client.Session(False, trial=trial)
        self.sockets.side_effect = [self.reply]
        self.beacon.recvfrom.return_value = b'q', (client.LOOP, 14001)
        self.conn.recv.side_effect = [client.frame(client.LAN, b'r'), client.frame(0, b'A'), b'']
        self.game.recvfrom.side_effect = [(b'a', (client.LOOP, 40000)),
                                          (b'b', (client.LOOP, 40000)),
                                          (b'c', (client.LOOP, 40001))]
        clock = self.mock('time.monotonic', return_value=0)

        def events():
            yield self.beacon
            yield self.conn
            yield self.game
            clock.return_value = 10
            yield self.conn
            clock.return_value = 11
            yield self.game
            self.rows = {40001: 102}
            clock.return_value = 17
            yield self.game
            yield self.conn
        order = events()
        self.mock('select.select', side_effect=lambda *args: ([next(order)], [], []))
        result = client.relay(self.conn, self.beacon, self.game, {client.LOOP}, session, 1600)
        self.assertEqual('server_closed', result)
        self.assertEqual((40, 1, 3, 1, 0), (session.window, session.changes, session.sent,
                                           session.received, session.dropped))
        self.emit.assert_any_call('client_gap', seconds=11, changes=0, wall=11, manual=False)
        self.emit.assert_any_call('client_transition_gap', seconds=6, changes=1, wall=17, manual=False)

    def test_observer_evidence(self):
        self.mock('Path.lstat', return_value=SimpleNamespace(st_mode=0o40700, st_uid=1000))
        self.mock('os.open', return_value=10)
        self.mock('os.fstat', return_value=SimpleNamespace(
            st_dev=1, st_ino=12, st_mode=0o100600, st_uid=1000, st_size=50))
        fake = self.mock('os.fdopen').return_value.__enter__.return_value
        path = Path('/private/observer/guest_travel.jsonl')
        first = b'{"event":"registered"}\n'
        marker = dict(event='manual_ready', leg=1, verified=True, local=0, players=0,
                      world='sanctuaryair_p')
        for invalid in [dict(verified=1), dict(leg=2), dict(leg=True), dict(players=1),
                        dict(local=False), dict(world='interlude_p'), dict(event='failed')]:
            fake.read.return_value = first
            observer = client.Trial(path)
            fake.read.return_value += json.dumps({**marker, **invalid}).encode() + b'\n'
            with self.assertRaises(ValueError):
                observer.read(1)
        fake.read.return_value = first
        observer = client.Trial(path)
        self.assertEqual('wait', observer.read(1))
        fake.read.return_value += json.dumps(marker).encode() + b'\n'
        self.assertEqual('ready', observer.read(1))
        fake.read.return_value += b'{"event":"stable","leg":1}\n'
        self.assertEqual('wait', observer.read(2))
        fake.read.return_value += json.dumps(dict(marker, leg=2, world='interlude_p')).encode() + b'\n'
        self.assertEqual('ready', observer.read(2))
        fake.read.return_value = first
        with self.assertRaises(ValueError):
            observer.read(2)


class SocketTableTests(unittest.TestCase):
    def test_loss_observations_are_per_socket_and_do_not_identify_ports(self):
        session = client.Session(False, trial=object())
        session.changes = 2
        session.peer = (40000, 90)
        def table(inode, count):
            return StringIO(f'head\n0: 0100007F:9C40 0 0 0:2000 0 0 1000 0 {inode} 2 0 {count}\n')
        with patch('builtins.open', side_effect=[table(90, 2), table(90, 2), table(90, 7), table(91, 1)]), \
                patch('lan_client.os.getuid', return_value=1000), \
                patch('lan_client.time.monotonic', side_effect=[10, 12, 14]), \
                patch('lan_client.emit') as emit:
            for now in [10, 11, 12]:
                self.assertTrue(session.active(now))
            session.used.add(2)
            session.peer = (40000, 91)
            self.assertTrue(session.active(14))
        self.assertEqual(emit.call_args_list, [
            call('udp_sample', wall=10, leg=2, manual=False, queue_bytes=8192, total=2, delta=None),
            call('udp_sample', wall=12, leg=2, manual=False, queue_bytes=8192, total=7, delta=5),
            call('udp_sample', wall=14, leg=2, manual=True, queue_bytes=8192, total=1, delta=None)])
        self.assertEqual({90: 7, 91: 1}, session.udp_drops)

    def test_relay_discards_are_separate_from_socket_losses(self):
        session = client.Session(False, trial=object())
        session.changes = 1
        session.discard('old_frame')
        session.absent = True
        session.discard('no_recipient')
        session.used.add(1)
        session.discard('no_recipient')
        session.absent = False
        session.discard('rejected_datagram')
        self.assertEqual(session.discards, {'1/automatic/old_frame': 1,
                          '1/gap/no_recipient': 2, '1/manual/rejected_datagram': 1})
        self.assertEqual((session.dropped, session.udp_drops), (4, {}))

    def test_queue_and_drops_only_for_verified_socket(self):
        session = client.Session(False)
        session.peer = (40000, 90)
        table = ('header\n0: 0100007F:9C40 0 0 0:2000 0 0 1000 0 90 2 0 7\n'
                 '1: 0100007F:9C41 0 0 0:9999 0 0 1000 0 92 2 0 700\n')
        with patch('builtins.open', return_value=StringIO(table)), \
                patch('lan_client.os.getuid', return_value=1000):
            self.assertTrue(session.active(1))
        self.assertEqual((8192, {90: 7}), (session.rx_peak, session.udp_drops))

    def test_table_excludes_broadcast_bad_uid_and_duplicates(self):
        def row(addr, port, uid, inode):
            return f'0: {addr}:{port:04X} 0 0 0 0 0 {uid} 0 {inode}\n'
        table = ('header\n' + row('FFFFFFFF', 14001, 1000, 5)
                 + row('00000000', 14001, 1000, 6)
                 + row('0100007F', 41000, 1000, 7)
                 + row('0100007F', 41001, 2000, 8)
                 + row('0100007F', 41002, 1000, 9)
                 + row('00000000', 41002, 1000, 10))
        with patch('builtins.open', return_value=StringIO(table)), \
                patch('lan_client.os.getuid', return_value=1000):
            self.assertEqual({14001: 6, 41000: 7, 41001: 0, 41002: 0},
                             client.local_ports(14001, 41000, 41001, 41002, 41003))


if __name__ == '__main__':
    unittest.main()
