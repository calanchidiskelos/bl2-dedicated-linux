"""One private BL2 connection. Only the isolated game process has this loopback."""
import os
from pathlib import Path
import selectors
import socket
import stat
import struct
import time

READY = b"BL2READY"
MAX_PACKET = 4096
GAME = ("127.0.0.1", 7777)
ENDPOINT = Path("/run/bl2-peer/guest.sock")


def frames(buf):
    while len(buf) >= 2:
        size = int.from_bytes(buf[:2], "big")
        if not 0 < size <= MAX_PACKET:
            raise ValueError("Invalid game frame")
        if len(buf) < 2+size:
            return
        packet = bytes(buf[2:size+2])
        del buf[:size+2]
        yield packet


def serve(listener, deadline, emit):
    """Bounded test, no client addresses or packet contents logged."""
    with selectors.DefaultSelector() as selector:
        selector.register(listener, selectors.EVENT_READ)
        while time.monotonic() < deadline:
            if not selector.select(1):
                continue
            conn, _ = listener.accept()
            with conn:
                _,uid,_ = struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                if uid != os.getuid():
                    continue
                try:
                    play(conn, deadline, emit)
                except (ValueError, OSError) as exc:
                    emit(link='error',kind=type(exc).__name__)
                # A single session per test, no replacement clients.
                return


def play(conn, deadline, emit):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as game, selectors.DefaultSelector() as selector:
        game.connect(GAME)
        game.settimeout(1)
        conn.settimeout(2)
        conn.sendall(READY)
        emit(link="connected")
        selector.register(conn, selectors.EVENT_READ)
        selector.register(game, selectors.EVENT_READ)
        buf = bytearray()
        received = sent = 0
        report = 0
        try:
            while time.monotonic() < deadline:
                for key, _ in selector.select(1):
                    if key.fileobj is conn:
                        data = conn.recv(16384)
                        if not data:
                            emit(link='client_eof')
                            return
                        buf.extend(data)
                        for packet in frames(buf):
                            game.send(packet)
                            received += 1
                    else:
                        reply = game.recv(MAX_PACKET+1)
                        if not 0 < len(reply) <= MAX_PACKET:
                            raise ValueError("Unexpected packet size")
                        conn.sendall(len(reply).to_bytes(2,"big")+reply)
                        sent += 1
                if time.monotonic() >= report or (received == 1 and sent == 0):
                    emit(to_game=received,from_game=sent)
                    report = time.monotonic()+(2 if received else 10)
            emit(link='deadline')
        finally:
            emit(link="closed",to_game=received,from_game=sent)


def listen(deadline, emit):
    if ([v for k,v in socket.if_nameindex()]!=['lo'] or os.getuid()!=1000
            or ENDPOINT.parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(ENDPOINT.parent.stat().st_mode) != 0o700):
        raise RuntimeError("Not the isolated user network")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
        listener.bind(str(ENDPOINT))
        try:
            listener.listen(1)
            emit(link='ready',destination='private-bl2')
            serve(listener,deadline,emit)
        finally:
            ENDPOINT.unlink(missing_ok=True)
