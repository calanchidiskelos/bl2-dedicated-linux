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


def private_test(outer):
    if (str(os.stat('/proc/self/ns/net').st_ino)==outer or
            [name for _, name in socket.if_nameindex()]!=['lo']):
        raise SystemExit('Needs its own isolated network')
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as stub:
        stub.settimeout(8)
        stub.bind(lan_peer.GAME)
        thread=threading.Thread(target=lan_peer.listen,
                                args=(time.monotonic()+10, lambda **kw:None),daemon=True)
        thread.start()
        request, source=stub.recvfrom(1024)
        assert request==b'lab-check'
        stub.sendto(b'lab-ok', source)
        thread.join(3)
        assert not thread.is_alive()


if __name__=='__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='--isolated':
        private_test(sys.argv[2])
    else:
        unittest.main()
