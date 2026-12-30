"""Small framing tests, including a real datagram echo inside a private netns only."""
import os
import socket
import struct
import threading
import time
import unittest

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
