"""Small framing tests, including a real datagram echo inside a private netns only."""
import os
import socket
import struct
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch, call

import lan_peer


class PeerTests(unittest.TestCase):
    def test_partial_frames(self):
        buf=bytearray(b'\x00')
        self.assertEqual(list(lan_peer.frames(buf)), [])
        buf.extend(b'\x03AB')
        self.assertEqual(list(lan_peer.frames(buf)), [])
        buf.extend(b'C\x00\x02xy')
        self.assertEqual(list(lan_peer.frames(buf)), [b'ABC', b'xy'])
        self.assertEqual(buf, b'')

    def test_invalid_length(self):
        for size in (0,4097,65535):
            with self.assertRaises(ValueError):
                list(lan_peer.frames(bytearray(struct.pack('!H',size))))

    def test_fixed_destination(self):
        self.assertEqual(lan_peer.GAME, ('127.0.0.1',7777))
        self.assertEqual(lan_peer.SEARCH, ('127.0.0.1',14001))

    def test_discovery_separates_search_from_game(self):
        buf=bytearray(b'\x80\x03AA')
        self.assertEqual(list(lan_peer.frames(buf,True)),[])
        buf.extend(b'B\x00\x02xy')
        self.assertEqual(list(lan_peer.frames(buf,True)),[(0x8000,b'AAB'),(0,b'xy')])
        self.assertEqual(buf, b'')

    def test_reject_search_on_old_client_and_invalid_sizes(self):
        for enabled, header in [(False,0x8001),(True,0x8000),(True,0x9001),(True,0x4001)]:
            with self.assertRaises(ValueError):
                list(lan_peer.frames(bytearray(struct.pack('!H',header)),enabled))


class SearchOnlyTests(unittest.TestCase):
    """Drive the framing and selector loop without binding a network interface."""
    def test_requires_discovery_before_any_socket(self):
        with patch.object(socket,'socket') as create:
            for fn,args in [(lan_peer.play,(None,10,None)),(lan_peer.serve,(None,10,None)),
                            (lan_peer.listen,(10,None))]:
                with self.assertRaises(ValueError):
                    fn(*args,search_only=True)
            create.assert_not_called()

    def test_listener_only_reports_success_from_forwarding_and_removes_endpoint(self):
        conn=MagicMock()
        conn.getsockopt.return_value=struct.pack('3i',1,1000,1000)
        listener=MagicMock()
        listener.__enter__.return_value=listener
        listener.accept.return_value=(conn,None)
        with patch.object(socket,'if_nameindex',return_value=[(1,'lo')]), \
                patch.object(os,'getuid',return_value=1000),patch.object(lan_peer,'ENDPOINT') as path, \
                patch.object(socket,'socket',return_value=listener), \
                patch.object(lan_peer.selectors,'DefaultSelector'),patch.object(lan_peer,'play') as play:
            path.parent.stat.return_value=SimpleNamespace(st_mode=0o700,st_uid=1000)
            deadline=time.monotonic()+1
            emit=MagicMock()
            play.side_effect=[True,False,OSError()]
            for expected in [True,False,False]:
                self.assertIs(lan_peer.listen(deadline,emit,True,True,True),expected)
                play.assert_called_with(conn,deadline,emit,True,True,True)
            self.assertEqual(path.unlink.call_count,3)

    def simulate(self,events,*,broadcast=False,deadline=60,search_only=True):
        self.conn=MagicMock()
        self.logs=[]
        self.now=0
        self.sockets=[]
        def create(*args):
            sock=MagicMock()
            sock.__enter__.return_value=sock
            self.sockets.append(sock)
            return sock
        def select(timeout):
            self.now+=timeout
            if not events:return []
            index,data=events.pop(0)
            if index is None:
                self.conn.recv.return_value=data
                obj=self.conn
            else:
                obj=self.sockets[index]
                obj.recvfrom.return_value=data
            key=SimpleNamespace(fileobj=obj,data=lan_peer.LAN)
            return [(key,1)]
        selector=MagicMock()
        selector.select.side_effect=select
        with patch.object(socket,'socket',side_effect=create), \
                patch.object(lan_peer.selectors,'DefaultSelector') as factory, \
                patch.object(time,'monotonic',side_effect=lambda:self.now):
            factory.return_value.__enter__.return_value=selector
            return lan_peer.play(self.conn,deadline,lambda **row:self.logs.append(row),
                                 True,broadcast,search_only)

    def test_drops_game_frames_and_times_out_twenty_seconds_after_first_reply(self):
        accepted=self.simulate([(None,b'\x00\x02xy\x80\x01Q'),(0,(b'A',lan_peer.SEARCH)),
                                (None,b'\x00\x01z\x80\x01P'),(0,(b'B',lan_peer.SEARCH))])
        self.assertIs(accepted,True)
        self.assertEqual(self.now,22)
        self.assertEqual(len(self.sockets),1)
        self.sockets[0].connect.assert_called_once_with(lan_peer.SEARCH)
        self.assertEqual(self.sockets[0].send.call_args_list,[call(b'Q'),call(b'P')])
        self.assertEqual(self.conn.sendall.call_args_list,[call(lan_peer.READY_LAN),
            call(b'\x80\x01A'),call(b'\x80\x01B')])
        self.assertEqual(self.logs[-2],dict(link='search_complete'))
        self.assertEqual(self.logs[-1],dict(link='closed',to_game=0,from_game=0,to_search=2,from_search=2))

    def test_broadcast_reply_never_opens_game_port_and_obeys_outer_deadline(self):
        self.assertIs(self.simulate([(None,b'\x80\x01Q'),(2,(b'R',lan_peer.SEARCH))],
                                    broadcast=True,deadline=8),True)
        self.assertEqual(self.now,8)
        self.assertEqual(len(self.sockets),3)
        self.sockets[0].connect.assert_called_once_with(lan_peer.SEARCH)
        for sock in self.sockets[1:]:
            sock.connect.assert_not_called()
            self.assertEqual(sock.bind.call_args.args[0][1],14001)

    def test_only_confirm_forwarded_search_replies(self):
        self.assertIs(self.simulate([(0,(b'A',lan_peer.SEARCH)),(None,b'\x00\x02xy\x80\x01Q'),
                                     (0,(b'B',lan_peer.GAME)),(None,b'')]),False)
        self.conn.sendall.assert_called_once_with(lan_peer.READY_LAN)
        self.assertIs(self.simulate([(None,b'\x00\x01Y')]),False)
        self.sockets[0].send.assert_not_called()
        self.assertIs(self.simulate([(None,b'\x80\x01Q'),(0,(b'A',lan_peer.SEARCH)),(None,b'')]),True)

    def test_normal_mode_still_relays_both_channels_without_shortening_deadline(self):
        accepted=self.simulate([(None,b'\x00\x02xy\x80\x01Q'),(1,(b'A',lan_peer.SEARCH))],
                               search_only=False)
        self.assertIs(accepted,False)
        self.assertEqual(self.now,60)
        self.sockets[0].connect.assert_called_once_with(lan_peer.GAME)
        self.sockets[0].send.assert_called_once_with(b'xy')
        self.sockets[1].connect.assert_called_once_with(lan_peer.SEARCH)
        self.sockets[1].send.assert_called_once_with(b'Q')


def private_test(outer, discovery=False, broadcast=False):
    if (str(os.stat('/proc/self/ns/net').st_ino)==outer or
            [name for _, name in socket.if_nameindex()]!=['lo']):
        raise SystemExit('Needs its own isolated network')
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as stub, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as search:
        stub.settimeout(8)
        stub.bind(lan_peer.GAME)
        if discovery:
            search.settimeout(8)
            if broadcast:
                search.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                search.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                search.bind(('0.0.0.0',lan_peer.SEARCH[1]))
            else:
                search.bind(lan_peer.SEARCH)
        thread=threading.Thread(target=lan_peer.listen,
                                args=(time.monotonic()+10, lambda **kw:None,discovery,broadcast),daemon=True)
        thread.start()
        if discovery:
            msg, source=search.recvfrom(1024)
            assert msg==b'lab-search'
            search.sendto(b'lab-found',('255.255.255.255',14001) if broadcast else source)
        request, source=stub.recvfrom(1024)
        assert request==b'lab-check'
        stub.sendto(b'lab-ok', source)
        thread.join(3)
        assert not thread.is_alive()


if __name__=='__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1] in ('--isolated','--isolated-lan','--isolated-broadcast'):
        private_test(sys.argv[2],sys.argv[1]!='--isolated',sys.argv[1]=='--isolated-broadcast')
    else:
        unittest.main()
