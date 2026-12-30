"""One private BL2 connection. Only the isolated game process has this loopback."""
import os
from contextlib import ExitStack
from pathlib import Path
import selectors
import socket
import stat
import struct
import time

READY = b"BL2READY"
READY_LAN = b"BL2LAN01"
LAN = 0x8000
MAX_PACKET = 4096
GAME = ("127.0.0.1", 7777)
SEARCH = ("127.0.0.1", 14001)
ENDPOINT = Path("/run/bl2-peer/guest.sock")


def frames(buf, discovery=False):
    while len(buf) >= 2:
        header = int.from_bytes(buf[:2], "big")
        channel = header & LAN if discovery else 0
        size = header ^ channel
        if not 0 < size <= MAX_PACKET:
            raise ValueError("Invalid game frame")
        if len(buf) < 2+size:
            return
        packet = bytes(buf[2:size+2])
        del buf[:size+2]
        yield (channel, packet) if discovery else packet


def serve(listener, deadline, emit, discovery=False, broadcast=False, search_only=False):
    """Bounded test, no client addresses or packet contents logged."""
    if search_only and not discovery:
        raise ValueError('Search-only requires discovery')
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
                    return play(conn, deadline, emit, discovery, broadcast, search_only)
                except (ValueError, OSError) as exc:
                    emit(link='error',kind=type(exc).__name__)
                # A single session per test, no replacement clients.
                return False
    return False


def play(conn, deadline, emit, discovery=False, broadcast=False, search_only=False):
    if search_only and not discovery:
        raise ValueError('Search-only requires discovery')
    with ExitStack() as stack, selectors.DefaultSelector() as selector:
        endpoints = {} if search_only else {0: GAME}
        if discovery:
            endpoints[LAN] = SEARCH
        ports = {}
        for channel, address in endpoints.items():
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            sock.connect(address)
            sock.settimeout(1)
            ports[channel] = sock
            selector.register(sock, selectors.EVENT_READ, channel)
        if broadcast:
            if not discovery:
                raise ValueError('Broadcast requires discovery')
            # Keep the query unicast to BL2. Collect replies on the beacon
            # port as well as replies to the originating ephemeral port.
            for dest in ('255.255.255.255','127.255.255.255'):
                receiver = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                receiver.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                receiver.bind((dest,SEARCH[1]))
                receiver.settimeout(1)
                selector.register(receiver,selectors.EVENT_READ,LAN)
            emit(search_broadcast=True)
        conn.settimeout(2)
        conn.sendall(READY_LAN if discovery else READY)
        emit(link="connected", discovery=discovery, search_only=search_only)
        selector.register(conn, selectors.EVENT_READ)
        buf = bytearray()
        counts = dict(to_game=0,from_game=0,to_search=0,from_search=0)
        report = 0
        try:
            while (remaining := deadline-time.monotonic()) > 0:
                for key, _ in selector.select(min(1,remaining)):
                    if time.monotonic()>=deadline:
                        break
                    if key.fileobj is conn:
                        data = conn.recv(16384)
                        if not data:
                            emit(link='client_eof')
                            return search_only and counts['from_search']>0
                        buf.extend(data)
                        for item in frames(buf, discovery):
                            channel, packet = item if discovery else (0, item)
                            if search_only and channel!=LAN:
                                continue
                            if channel and counts['to_search']>=12:
                                raise ValueError('Search limit reached')
                            ports[channel].send(packet)
                            counts['to_search' if channel else 'to_game'] += 1
                            if channel or counts['to_game']==1:
                                report = 0
                    else:
                        channel = key.data
                        reply, sender = key.fileobj.recvfrom(MAX_PACKET+1)
                        if sender!=endpoints[channel]:
                            continue
                        if channel and not 0 < counts['to_search'] - counts['from_search']:
                            continue
                        if not 0 < len(reply) <= MAX_PACKET:
                            raise ValueError("Unexpected packet size")
                        conn.sendall((channel | len(reply)).to_bytes(2,"big")+reply)
                        counts['from_search' if channel else 'from_game'] += 1
                        if channel:
                            if search_only and counts['from_search']==1:
                                deadline=min(deadline,time.monotonic()+20)
                            emit(search_reply='unicast' if key.fileobj is ports[LAN] else 'broadcast')
                            report = 0
                if time.monotonic() >= report:
                    emit(**counts)
                    report = time.monotonic()+(2 if counts['to_game'] else 10)
            verified=search_only and counts['from_search']>0
            emit(link='search_complete' if verified else 'deadline')
            return verified
        finally:
            emit(link="closed",**counts)


def listen(deadline, emit, discovery=False, broadcast=False, search_only=False):
    if search_only and not discovery:
        raise ValueError('Search-only requires discovery')
    if ([v for k,v in socket.if_nameindex()]!=['lo'] or os.getuid()!=1000
            or ENDPOINT.parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(ENDPOINT.parent.stat().st_mode) != 0o700):
        raise RuntimeError("Not the isolated user network")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
        listener.bind(str(ENDPOINT))
        try:
            listener.listen(1)
            emit(link='ready',destination='private-bl2',discovery=discovery,search_only=search_only)
            return serve(listener,deadline,emit,discovery,broadcast,search_only)
        finally:
            ENDPOINT.unlink(missing_ok=True)
