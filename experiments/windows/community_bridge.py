"""Bounded BL2 LAN transport for the Windows Caustic Caverns server."""
import argparse
import asyncio
from contextlib import closing, suppress
import ipaddress
from pathlib import Path
import socket
import ssl
import struct
import time

VPS = "192.0.2.49"
GUEST = "192.0.2.50"
PORT = 17777
CAPACITY = 4
SEARCH = 0x8000
MAX_DATAGRAM = 4096
MAX_QUEUE = 8 * MAX_DATAGRAM
BEACON_MODES = ("unicast", "broadcast", "fixed", "shared")


def _socket(source, endpoint):
    # Connected UDP sockets have exactly one destination and one response source.
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((source, 0))
        sock.connect(endpoint)
        sock.setblocking(False)
        return sock
    except BaseException:
        sock.close()
        raise


async def _frame(reader, channel, idle):
    header = await asyncio.wait_for(reader.readexactly(2), idle)
    length = struct.unpack("!H", header)[0] ^ channel
    if not 1 <= length <= MAX_DATAGRAM:
        raise ValueError("Invalid channel or size")
    return await asyncio.wait_for(reader.readexactly(length), 5)


async def _send(writer, channel, data):
    if not 1 <= len(data) <= MAX_DATAGRAM:
        raise ValueError("Invalid game response")
    writer.write(struct.pack("!H", len(data) | channel) + data)
    await asyncio.wait_for(writer.drain(), 5)


async def _to_game(loop, reader, game):
    # Allow bursts but limit work and bandwidth per slot.
    previous, credit = time.monotonic(), 256
    while True:
        packet = await _frame(reader, 0, 90)
        now = time.monotonic()
        credit = min(256, credit + (now - previous) * 256)
        if credit < 1:
            raise ValueError("Rate limit")
        credit -= 1
        previous = now
        await asyncio.wait_for(loop.sock_sendall(game, packet), 5)


async def _from_game(loop, writer, game):
    while True:
        reply = await loop.sock_recv(game, MAX_DATAGRAM + 1)
        await _send(writer, 0, reply)


class _Discovery:
    """Keep UDP 14001 private and allocate it only for one outstanding search."""

    def __init__(self, local, endpoint, mode):
        if mode not in BEACON_MODES:
            raise ValueError("Invalid discovery mode")
        self.mode = mode
        self.endpoint = endpoint
        # Hub validates the complete tuple. Local fixtures always use dynamic ports.
        self.address = (local, 14001 if local == VPS else 0)
        self.lock = asyncio.Lock()
        self.bound = None

    def listener(self):
        # Never bind wildcard or limited broadcast on the Windows host. Winsock
        # delivery of broadcasts to an interface-specific bind needs a live test.
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if self.mode == "shared":
                # The local test game already owns a wildcard beacon socket.
                # Still bind our receiver exclusively to the private interface.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            elif hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(self.address)
            sock.setblocking(False)
            return sock
        except BaseException:
            sock.close()
            raise

    async def _receive(self, loop, sock):
        while True:
            packet, sender = await loop.sock_recvfrom(sock, MAX_DATAGRAM + 1)
            if sender == self.endpoint and 1 <= len(packet) <= MAX_DATAGRAM:
                return packet

    async def _exchange(self, loop, search, shared, query):
        if self.mode == "fixed":
            await asyncio.wait_for(loop.sock_sendto(shared, query, self.endpoint), 5)
            return await asyncio.wait_for(self._receive(loop, shared), 12)

        await asyncio.wait_for(loop.sock_sendall(search, query), 5)
        # Keep the originating ephemeral port eligible for ordinary replies.
        pending = [asyncio.create_task(loop.sock_recv(search, MAX_DATAGRAM + 1)),
                   asyncio.create_task(self._receive(loop, shared))]
        try:
            async with asyncio.timeout(12):
                done, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                return pending[0].result() if pending[0] in done else pending[1].result()
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def discover(self, search, query):
        loop = asyncio.get_running_loop()
        if self.mode == "unicast":
            await asyncio.wait_for(loop.sock_sendall(search, query), 5)
            return await asyncio.wait_for(loop.sock_recv(search, MAX_DATAGRAM + 1), 12)

        # No documented correlation token. Never fan out a reply to other peers.
        # Close the listener and discard queued packets before the next request.
        async with self.lock:
            with self.listener() as shared:
                self.bound = shared.getsockname()
                try:
                    return await self._exchange(loop, search, shared, query)
                finally:
                    self.bound = None


async def _session(reader, writer, local, target, discovery):
    loop = asyncio.get_running_loop()
    with closing(_socket(local, target)) as game, closing(_socket(local, discovery.endpoint)) as search:
        writer.write(b"BL2LAN01")
        await asyncio.wait_for(writer.drain(), 5)
        # One real search and reply before the game channel can carry traffic.
        query = await _frame(reader, SEARCH, 180)
        reply = await discovery.discover(search, query)
        await _send(writer, SEARCH, reply)
        tasks = [asyncio.create_task(_to_game(loop, reader, game)),
                 asyncio.create_task(_from_game(loop, writer, game))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


class Hub:
    """One loop owns admission. Each client owns two independent source ports."""

    def __init__(self, local=VPS, game=(GUEST, 7777), beacon=(GUEST, 14001), *,
                 beacon_mode="unicast"):
        if (local, game, beacon) != (VPS, (GUEST, 7777), (GUEST, 14001)):
            if not (local == game[0] == beacon[0] == "127.0.0.1" and game != beacon
                    and all(type(p) is int and 1 <= p <= 65535 for p in (game[1], beacon[1]))):
                raise ValueError("Only the VM or local integration fixtures are supported")
        self.local, self.game, self.beacon = local, game, beacon
        self.discovery = _Discovery(local, beacon, beacon_mode)
        self._active = set()
        self.closed = False

    @property
    def connections(self):
        return len(self._active)

    async def accept(self, reader, writer):
        owner = asyncio.current_task()
        try:
            if self.closed or self.connections >= CAPACITY:
                writer.write(b"BL2FULL!")
                await asyncio.wait_for(writer.drain(), 2)
                return
            self._active.add(owner)
            writer.transport.set_write_buffer_limits(high=MAX_QUEUE, low=MAX_DATAGRAM)
            await _session(reader, writer, self.local, self.game, self.discovery)
        except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            # A malformed or disconnected peer cannot stop other sessions.
            pass
        finally:
            self._active.discard(owner)
            writer.close()
            with suppress(OSError, asyncio.TimeoutError):
                await asyncio.wait_for(writer.wait_closed(), 2)

    async def close(self):
        self.closed = True
        pending = tuple(self._active)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def server_context(bind, cert, key, publish):
    """Only explicit TLS deployments may listen beyond the machine."""
    ip = ipaddress.IPv4Address(bind)
    if not publish:
        if str(ip) != "127.0.0.1" or cert is not None or key is not None:
            raise ValueError("Use loopback for local probes")
        return None
    if (not cert or not key or ip.is_unspecified or ip.is_loopback or ip.is_multicast
            or ip.is_reserved or ip.is_link_local or str(ip) in (GUEST, VPS)):
        raise ValueError("A specific interface and TLS certificate are required")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key, password=b"")
    return context


async def check_link(beacon_mode="unicast"):
    """Reserve ports on the private adapter. Do not send probes to the game."""
    hub = Hub(beacon_mode=beacon_mode)
    if beacon_mode != "unicast":
        with hub.discovery.listener():
            print("Porta di ricerca disponibile sulla scheda privata.")
    server = await asyncio.start_server(hub.accept, "127.0.0.1", PORT, limit=MAX_QUEUE)
    writers = []
    try:
        async with asyncio.timeout(12):
            for n in range(5):
                reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
                writers.append(writer)
                if await reader.readexactly(8) != (b"BL2LAN01" if n < CAPACITY else b"BL2FULL!"):
                    raise ValueError("Unexpected transport handshake")
            if hub.connections != CAPACITY:
                raise ValueError("Unexpected reservation count")
            print("Quattro canali pronti. Quinto respinto. Nessun pacchetto inviato al gioco.")
    finally:
        server.close()
        for writer in writers:
            writer.close()
        await hub.close()
        await server.wait_closed()
        await asyncio.gather(*(w.wait_closed() for w in writers), return_exceptions=True)


async def run(bind, context, beacon_mode="unicast"):
    hub = Hub(beacon_mode=beacon_mode)
    # Do not advertise a service on a host without the private game link.
    with closing(_socket(hub.local, hub.beacon)):
        pass
    options = dict(ssl=context, ssl_handshake_timeout=8, ssl_shutdown_timeout=2) if context else {}
    server = await asyncio.start_server(hub.accept, bind, PORT, family=socket.AF_INET,
                                        limit=MAX_QUEUE, backlog=8, **options)
    print("Trasporto TLS pronto." if context else "Prova locale pronta.", flush=True)
    print(f"Modalità ricerca LAN {beacon_mode}", flush=True)
    try:
        last = None
        while True:
            if last != hub.connections:
                last = hub.connections
                print(f"Collegamenti di trasporto attivi {last}/{CAPACITY}", flush=True)
            await asyncio.sleep(1)
    finally:
        server.close()
        await hub.close()
        await server.wait_closed()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--beacon-mode", choices=BEACON_MODES, default="broadcast",
                        help="broadcast also listens on private UDP 14001, fixed also sends from 14001, "
                             "shared allows the game on the same host during a local probe")
    parser.add_argument("--check-link", action="store_true", help="Local socket setup only, no game datagrams")
    args = parser.parse_args()
    try:
        context = server_context(args.bind, args.cert, args.key, args.publish)
        if args.check_link and args.publish:
            parser.error("--check-link is local only")
        if args.publish and args.beacon_mode == "shared":
            parser.error("shared is local only")
        asyncio.run(check_link(args.beacon_mode) if args.check_link
                    else run(args.bind, context, args.beacon_mode))
    except (ValueError, OSError, asyncio.IncompleteReadError):
        parser.exit(2, "Verificare il collegamento privato alla VM, la porta e la configurazione TLS.\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
