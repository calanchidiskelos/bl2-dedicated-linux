"""Synthetic traffic only. No listener, game or network is needed."""
import os
import socket
import struct
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import lan_peer as peer


START = [('open', None, b'\x00\x01A'), ('open', 0, (b'B', peer.GAME))]
OUTBOUND = START + [('pause', None, b'\x00\x01X'), ('pause', 0, (b'T', peer.GAME)),
                    ('reopen', 0, (b'Z', peer.GAME))]
EXCHANGE = [('reopen', None, b'\x00\x01C'), ('reopen', 2, (b'D', peer.GAME))]


class ReconnectTests(unittest.TestCase):
    def run_peer(self, events, initial='open', deadline=100, round_trip=False):
        self.logs = []
        self.sockets = []
        self.conn = MagicMock()
        self.selector = MagicMock()
        self.state = initial
        self.clock = 0
        self.changes = []
        events = iter(events)

        def create(*args):
            sock = MagicMock()
            sock.__enter__.return_value = sock
            index = len(self.sockets)
            self.sockets.append(sock)
            sock.connect.side_effect = lambda dest: self.changes.append(('connect', index, dest))
            sock.close.side_effect = lambda: self.changes.append(('close', index))
            return sock

        def select(timeout):
            self.clock += timeout
            event = next(events, None)
            if event is None:
                return []
            self.state, index, payload = event
            if index is None:
                obj = self.conn
                obj.recv.return_value = payload
            else:
                obj = self.sockets[index]
                obj.recvfrom.side_effect = payload if isinstance(payload, Exception) else None
                obj.recvfrom.return_value = payload
            return [(SimpleNamespace(fileobj=obj, data=peer.LAN if index == 1 else 0), 1)]

        self.selector.select.side_effect = select
        with patch.object(socket,'socket',side_effect=create), \
                patch.object(peer.selectors,'DefaultSelector') as factory, \
                patch.object(time,'monotonic',side_effect=lambda:self.clock):
            factory.return_value.__enter__.return_value = self.selector
            return peer.play(self.conn,deadline,lambda **r:self.logs.append(r),
                             discovery=True,gate=lambda:self.state,round_trip=round_trip)

    def test_return_with_second_port_and_no_replay_or_new_discovery(self):
        self.run_peer(OUTBOUND + EXCHANGE + [
            ('pause2', None, b'\x00\x01X\x00\x02Y'),
            ('pause2', 2, ConnectionRefusedError()),
            ('pause2', 2, (b'U', peer.GAME)),
            ('reopen2', 2, (b'Z', peer.GAME)),
            ('reopen2', None, b'Y\x80\x01Q\x00\x01E'),
            ('reopen2', 3, (b'F', peer.GAME)),
            ('reopen2', None, b''),
        ], round_trip=True)
        self.assertEqual(self.changes, [('connect',0,peer.GAME),('connect',1,peer.SEARCH),
                                        ('connect',2,peer.GAME),('close',0),
                                        ('connect',3,peer.GAME),('close',2)])
        self.assertEqual(self.selector.unregister.call_args_list,
                         [call(self.sockets[0]), call(self.sockets[2])])
        self.sockets[1].send.assert_not_called()
        for index, body in [(0,b'A'), (2,b'C'), (3,b'E')]:
            self.sockets[index].send.assert_called_once_with(body)
        self.assertEqual(self.conn.sendall.call_args_list,
                         [call(peer.READY_LAN)] + [call(b'\x00\x01' + bytes([b])) for b in b'BTDUF'])
        restarts = [r for r in self.logs if r.get('link') == 'reopen']
        self.assertEqual([(r['paused_packets'],r['to_game'],r['from_game']) for r in restarts],
                         [(1,1,2), (2,2,4)])
        self.assertEqual(self.logs[-1], dict(link='closed',to_game=3,from_game=5,
                                             to_search=0,from_search=0))

    def test_return_requires_explicit_mode_and_an_exchange_after_first_reopen(self):
        for mode, traffic in [(False,EXCHANGE), (True,[]), (True,EXCHANGE[:1]),
                              (True,EXCHANGE[1:]), (True,[('reopen',None,b'\x80\x01Q')])]:
            with self.subTest(mode=mode,traffic=traffic):
                self.run_peer(OUTBOUND + traffic + [('pause2',None,b'\x00\x01X')], round_trip=mode)
                self.assertEqual(self.logs[-2], dict(link='failed', reason='travel_gate'))
                self.assertEqual(len(self.sockets), 3)

    def test_return_rejects_skipped_out_of_order_or_third_leg(self):
        for phases in [('pause2',), ('pause','reopen2')]:
            self.run_peer(START + [(p,None,b'\x00\x01X') for p in phases], round_trip=True)
            self.assertEqual(self.logs[-2],dict(link='failed',reason='travel_gate'))
        for phases in [('reopen2',), ('pause2','reopen'), ('pause2','open'),
                       ('pause2','reopen2','pause3'), ('pause2','reopen2','pause2')]:
            self.run_peer(OUTBOUND + EXCHANGE + [(p,None,b'\x00\x01X') for p in phases], round_trip=True)
            self.assertEqual(self.logs[-2],dict(link='failed',reason='travel_gate'))
            self.assertLessEqual(len(self.sockets),4)

    def test_second_pause_timeout_and_outer_deadline(self):
        seq = OUTBOUND + EXCHANGE + [('pause2', None, b'\x00\x01X')]
        self.run_peer(seq,round_trip=True)
        self.assertEqual(self.clock,len(seq)+50)
        self.assertEqual(self.logs[-2],dict(link='failed',reason='pause_timeout'))
        self.run_peer(seq,round_trip=True,deadline=len(seq)+3)
        self.assertEqual(self.clock,len(seq)+3)
        self.assertEqual(self.logs[-2],dict(link='deadline'))

    def test_old_travel_messages_forwarded_and_new_game_port_is_distinct(self):
        self.run_peer(START + [
            ('pause', None, b'\x00\x01X'),
            ('pause', 0, (b'T', peer.GAME)),
            ('pause', 0, ConnectionRefusedError()),
            ('pause', 0, (b'D', peer.GAME)),
            ('reopen', 0, (b'Z', peer.GAME)),
            ('reopen', None, b'\x00\x01C'),
            ('reopen', 2, (b'E', peer.GAME)),
            ('reopen', None, b''),
        ])
        self.assertEqual(self.changes, [('connect',0,peer.GAME),('connect',1,peer.SEARCH),
                                        ('connect',2,peer.GAME),('close',0)])
        self.selector.unregister.assert_called_once_with(self.sockets[0])
        self.sockets[0].send.assert_called_once_with(b'A')
        self.sockets[2].send.assert_called_once_with(b'C')
        self.assertEqual(self.conn.sendall.call_args_list, [
            call(peer.READY_LAN),call(b'\x00\x01B'),call(b'\x00\x01T'),
            call(b'\x00\x01D'),call(b'\x00\x01E')])
        self.assertEqual(self.logs[-1],dict(link='closed',to_game=2,from_game=4,
                                          to_search=0,from_search=0))
        restart,=[r for r in self.logs if r.get('link')=='reopen']
        self.assertEqual((restart['paused_packets'],restart['to_game'],restart['from_game']),(1,1,3))
        self.assertEqual([r['link'] for r in self.logs if 'link' in r],
                         ['connected','pause','reopen','client_eof','closed'])

    def test_split_frame_not_replayed_or_mistaken_for_new_data(self):
        self.run_peer(START + [('pause',None,b'\x00\x02X'),('reopen',None,b'Y\x00\x01N')])
        self.sockets[2].send.assert_called_once_with(b'N')

    def test_only_one_lan_search_even_across_transition(self):
        self.run_peer([('open',None,b'\x80\x01Q\x80\x01X'),('open',1,(b'R',peer.SEARCH))]
                      + START + [('pause',None,b'\x80\x01Y'),('reopen',None,b'\x80\x01Z')])
        self.sockets[1].send.assert_called_once_with(b'Q')
        self.assertEqual(self.logs[-1]['from_search'],1)
        self.assertEqual(self.logs[-1]['to_search'],1)

    def test_refusal_outside_game_pause_is_not_ignored(self):
        for events in [START+[('open',0,ConnectionRefusedError())],
                       START+[('pause',1,ConnectionRefusedError())],
                       START+[('pause',None,b'\x00\x01X'),('reopen',None,b'\x00\x01Y'),
                              ('reopen',2,ConnectionRefusedError())]]:
            with self.assertRaises(ConnectionRefusedError):
                self.run_peer(events)

    def test_requires_open_and_prior_bidirectional_game_traffic(self):
        for stage in ('pause','reopen','failed',None):
            self.assertFalse(self.run_peer([],initial=stage))
            self.assertFalse(self.sockets)
        for history in ([], START[:1], START[1:]):
            self.run_peer(history + [('pause',None,b'\x00\x01X')])
            self.assertEqual(self.logs[-2],dict(link='failed',reason='travel_gate'))

    def test_no_reverse_skipped_or_repeated_transitions(self):
        for steps in [('reopen',),('pause','open'),('pause','reopen','pause'),
                      ('pause','reopen','open'),('pause','failed'),('unknown',)]:
            with self.subTest(steps=steps):
                self.run_peer(START + [(state,None,b'\x00\x01X') for state in steps])
                self.assertEqual(self.logs[-2],dict(link='failed',reason='travel_gate'))

    def test_pause_has_strict_limit_and_does_not_extend_outer_deadline(self):
        self.run_peer(START + [('pause',None,b'\x00\x01X')])
        self.assertEqual(self.clock,53)
        self.assertEqual(self.logs[-2],dict(link='failed',reason='pause_timeout'))
        self.run_peer(START + [('pause',None,b'\x00\x01X')],deadline=6)
        self.assertEqual(self.clock,6)
        self.assertEqual(self.logs[-2],dict(link='deadline'))

    def test_listener_passes_gate_to_same_peer_only(self):
        conn = MagicMock()
        conn.getsockopt.return_value = struct.pack('3i',1,1000,1000)
        listener = MagicMock()
        listener.__enter__.return_value = listener
        listener.accept.return_value = (conn,None)
        with patch.object(socket,'if_nameindex',return_value=[(1,'lo')]), \
                patch.object(os,'getuid',return_value=1000),patch.object(peer,'ENDPOINT') as path, \
                patch.object(socket,'socket',return_value=listener), \
                patch.object(peer.selectors,'DefaultSelector'),patch.object(peer,'play') as play:
            path.parent.stat.return_value = SimpleNamespace(st_mode=0o700,st_uid=1000)
            deadline = time.monotonic()+1
            emit = MagicMock()
            gate = MagicMock(return_value='open')
            peer.listen(deadline,emit,True,gate=gate)
            play.assert_called_once_with(conn,deadline,emit,True,False,False,gate=gate)
            listener.accept.assert_called_once()
            play.reset_mock()
            peer.listen(deadline,emit,True,gate=gate,round_trip=True)
            play.assert_called_once_with(conn,deadline,emit,True,False,False,gate=gate,round_trip=True)

    def test_reject_search_only_or_non_callable_gate_before_opening_sockets(self):
        with patch.object(socket,'socket') as create:
            for fn,args in [(peer.play,(None,10,None)),(peer.serve,(None,10,None)),
                            (peer.listen,(10,None))]:
                with self.assertRaises(ValueError):
                    fn(*args,discovery=True,search_only=True,gate=lambda:'open')
                with self.assertRaises(ValueError):
                    fn(*args,gate='open')
                with self.assertRaises(ValueError):
                    fn(*args,round_trip=True)
                with self.assertRaises(ValueError):
                    fn(*args,gate=lambda:'open',round_trip='yes')
            create.assert_not_called()


def isolated_reconnect(outer):
    """Exercise live local sockets only inside a fresh loopback-only namespace."""
    from contextlib import ExitStack
    import threading
    if (str(os.stat('/proc/self/ns/net').st_ino)==outer or
            [name for _,name in socket.if_nameindex()]!=['lo']):
        raise SystemExit('Needs its own isolated network')
    left,right=socket.socketpair()
    events=[]
    phase='open'
    def run():
        with right:
            peer.play(right,time.monotonic()+15,lambda **r:events.append(r),
                      discovery=True,gate=lambda:phase,round_trip=True)
    def wait_for(link,count):
        until=time.monotonic()+2
        while time.monotonic()<until:
            if sum(r.get('link')==link for r in events)==count:
                return
            time.sleep(.01)
        raise AssertionError((link,count))
    def bind_game(stack):
        game=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
        game.bind(peer.GAME)
        game.settimeout(3)
        return game
    thread=threading.Thread(target=run,daemon=True)
    with left, ExitStack() as stack:
        game=bind_game(stack)
        left.settimeout(3)
        thread.start()
        assert left.recv(8,socket.MSG_WAITALL)==peer.READY_LAN
        left.sendall(b'\x00\x01A')
        msg,first=game.recvfrom(1024)
        assert msg==b'A'
        game.sendto(b'B',first)
        assert left.recv(3,socket.MSG_WAITALL)==b'\x00\x01B'
        for leg,suffix,request,reply in [(1,'',b'C',b'D'),(2,'2',b'E',b'F')]:
            phase='pause'+suffix
            left.sendall(b'\x00\x01X')
            wait_for('pause',leg)
            game.sendto(b'T',first)
            assert left.recv(3,socket.MSG_WAITALL)==b'\x00\x01T'
            game.close()
            game=bind_game(stack)
            phase='reopen'+suffix
            wait_for('reopen',leg)
            left.sendall(b'\x00\x01'+request)
            msg,second=game.recvfrom(1024)
            assert msg==request and first!=second
            game.sendto(reply,second)
            assert left.recv(3,socket.MSG_WAITALL)==b'\x00\x01'+reply
            first=second
    thread.join(3)
    assert not thread.is_alive() and events[-1]['link']=='closed'
    assert (events[-1]['to_game'],events[-1]['from_game'])==(3,5)
    assert [r['paused_packets'] for r in events if r.get('link')=='reopen']==[1,1]
    print('Private UDP round trip verified')


if __name__ == '__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='--isolated':
        isolated_reconnect(sys.argv[2])
    else:
        unittest.main()
