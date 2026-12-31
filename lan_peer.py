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


def _validate(discovery, search_only, gate, round_trip=False, recovery=False, recovery_ports=None):
    if search_only and not discovery:
        raise ValueError('Search-only requires discovery')
    if gate is not None and (search_only or not callable(gate)):
        raise ValueError('Invalid travel gate')
    if type(round_trip) is not bool or (round_trip and gate is None):
        raise ValueError('Round trip requires a travel gate')
    if type(recovery) is not bool or (recovery and (gate is not None or recovery_ports is None)):
        raise ValueError('Recovery requires a fresh session after the return')
    if recovery_ports is not None:
        # A private in-memory set shared by the two sequential invocations.
        # The round trip reserves three game sources and one search source.
        if (not discovery or search_only or recovery == round_trip
                or type(recovery_ports) is not set or len(recovery_ports) != (4 if recovery else 0)
                or any(type(p) is not int or not 1 <= p <= 65535 for p in recovery_ports)):
            raise ValueError('Invalid recovery port history')


class _TravelGate:
    """One outbound change, or an explicitly enabled outbound and return."""
    def __init__(self, read, emit, round_trip=False):
        self.read = read
        self.emit = emit
        self.state = None
        self.until = None
        self.steps = ('open', 'pause', 'reopen') + (('pause2', 'reopen2') if round_trip else ())
        self.next_step = 0
        self.sent = self.received = 0

    @property
    def paused(self):
        return self.state in ('pause', 'pause2')

    def poll(self, counts):
        try:
            stage = self.read()
        except Exception:
            stage = 'failed'
        now = time.monotonic()
        if self.paused and now >= self.until:
            self.emit(link='failed', reason='pause_timeout')
            return False
        if stage == self.state and self.state is not None:
            return True
        if (self.next_step >= len(self.steps) or stage != self.steps[self.next_step]
                or (stage in ('pause', 'pause2') and
                    (counts['to_game'] <= self.sent or counts['from_game'] <= self.received))):
            self.emit(link='failed', reason='travel_gate')
            return False
        self.state = stage
        self.next_step += 1
        if self.paused:
            self.until = now + 50
            self.emit(link='pause')
        else:
            # Exclude old-port travel messages from the next leg's proof.
            self.sent, self.received = counts['to_game'], counts['from_game']
        return True


def serve(listener, deadline, emit, discovery=False, broadcast=False, search_only=False, gate=None,
          *, round_trip=False, recovery=False, recovery_ports=None):
    """Bounded test, no client addresses or packet contents logged."""
    _validate(discovery, search_only, gate, round_trip, recovery, recovery_ports)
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
                    options = {} if gate is None else {'gate':gate}
                    if round_trip:
                        options['round_trip'] = True
                    if recovery_ports is not None:
                        options.update(recovery=recovery, recovery_ports=recovery_ports)
                    return play(conn, deadline, emit, discovery, broadcast, search_only, **options)
                except (ValueError, OSError) as exc:
                    emit(link='error',kind=type(exc).__name__)
                # A single session per test, no replacement clients.
                return False
    return False


def play(conn, deadline, emit, discovery=False, broadcast=False, search_only=False, gate=None,
         *, round_trip=False, recovery=False, recovery_ports=None):
    _validate(discovery, search_only, gate, round_trip, recovery, recovery_ports)
    counts = dict(to_game=0,from_game=0,to_search=0,from_search=0)
    travel = _TravelGate(gate,emit,round_trip) if gate is not None else None
    if travel and not travel.poll(counts):
        return False
    with ExitStack() as stack, selectors.DefaultSelector() as selector:
        endpoints = {} if search_only else {0: GAME}
        if discovery:
            endpoints[LAN] = SEARCH
        ports = {}
        def connect(channel):
            # Keep any colliding socket out of the selector and owned by the
            # stack until shutdown. The kernel cannot assign its port again.
            attempts = 1 if recovery_ports is None else len(recovery_ports) + 1
            for _ in range(attempts):
                sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                sock.connect(endpoints[channel])
                if recovery_ports is None:
                    break
                source = sock.getsockname()[1]
                if source not in recovery_ports:
                    recovery_ports.add(source)
                    break
            else:
                raise ValueError('Fresh UDP source unavailable')
            sock.settimeout(1)
            ports[channel] = sock
            selector.register(sock, selectors.EVENT_READ, channel)
        for channel in endpoints:
            if channel or not recovery:
                connect(channel)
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
        discard_partial = False
        paused_packets = 0
        report = 0
        try:
            while (remaining := deadline-time.monotonic()) > 0:
                wait = min(1,remaining)
                if travel and travel.paused:
                    wait = min(wait, max(0, travel.until - time.monotonic()))
                ready = selector.select(wait)
                if travel:
                    was_paused = travel.paused
                    if not travel.poll(counts):
                        return False
                    if was_paused and not travel.paused:
                        # Connect first so the kernel cannot reuse the old source
                        # port. Ignore stale readiness events from this batch.
                        old = ports[0]
                        connect(0)
                        selector.unregister(old)
                        old.close()
                        # Finish parsing a split frame but never replay it.
                        discard_partial = bool(buf)
                        emit(link='reopen',paused_packets=paused_packets + int(discard_partial),**counts)
                        paused_packets = 0
                # A game frame queued before the reply, even split over two
                # reads, must not become the first packet of the new session.
                await_search = recovery and not counts['from_search']
                for key, _ in ready:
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
                            if discard_partial:
                                discard_partial = False
                                continue
                            if travel and (travel.paused
                                           or (channel and (counts['to_search'] or travel.state != 'open'))):
                                if travel.paused:paused_packets+=1
                                continue
                            if search_only and channel!=LAN:
                                continue
                            if recovery and ((channel and counts['to_search']) or
                                             (not channel and await_search)):
                                continue
                            if channel and counts['to_search']>=12:
                                raise ValueError('Search limit reached')
                            ports[channel].send(packet)
                            counts['to_search' if channel else 'to_game'] += 1
                            if channel or counts['to_game']==1:
                                report = 0
                    else:
                        channel = key.data
                        if not channel and key.fileobj is not ports.get(0):
                            continue
                        try:
                            reply, sender = key.fileobj.recvfrom(MAX_PACKET+1)
                        except ConnectionRefusedError:
                            # The old game's listener can disappear while BL2
                            # loads. Keep reading its final travel notifications.
                            if not channel and travel and travel.paused:
                                continue
                            raise
                        if channel and travel and travel.state != 'open':
                            continue
                        if sender!=endpoints[channel]:
                            continue
                        if recovery and not channel and not counts['to_game']:
                            continue
                        if channel and not 0 < counts['to_search'] - counts['from_search']:
                            continue
                        if not 0 < len(reply) <= MAX_PACKET:
                            raise ValueError("Unexpected packet size")
                        if recovery and channel:
                            connect(0)
                        conn.sendall((channel | len(reply)).to_bytes(2,"big")+reply)
                        counts['from_search' if channel else 'from_game'] += 1
                        if channel:
                            if search_only and counts['from_search']==1:
                                deadline=min(deadline,time.monotonic()+20)
                            emit(search_reply='unicast' if key.fileobj is ports[LAN] else 'broadcast')
                            report = 0
                if await_search and counts['from_search'] and buf:
                    discard_partial = True
                if time.monotonic() >= report:
                    emit(**counts)
                    report = time.monotonic()+(2 if counts['to_game'] else 10)
            verified=search_only and counts['from_search']>0
            emit(link='search_complete' if verified else 'deadline')
            return verified
        finally:
            emit(link="closed",**counts)


def listen(deadline, emit, discovery=False, broadcast=False, search_only=False, gate=None,
           *, round_trip=False, recovery=False, recovery_ports=None):
    _validate(discovery, search_only, gate, round_trip, recovery, recovery_ports)
    if ([v for k,v in socket.if_nameindex()]!=['lo'] or os.getuid()!=1000
            or ENDPOINT.parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(ENDPOINT.parent.stat().st_mode) != 0o700):
        raise RuntimeError("Not the isolated user network")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
        listener.bind(str(ENDPOINT))
        try:
            listener.listen(1)
            emit(link='ready',destination='private-bl2',discovery=discovery,search_only=search_only,
                 **({'recovery':True} if recovery else {}))
            return serve(listener,deadline,emit,discovery,broadcast,search_only,
                         gate=gate,round_trip=round_trip,recovery=recovery,recovery_ports=recovery_ports)
        finally:
            ENDPOINT.unlink(missing_ok=True)
