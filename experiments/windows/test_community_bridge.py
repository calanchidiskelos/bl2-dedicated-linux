"""Loopback-only transport tests with two simulated UDP services and real TCP streams."""

import asyncio
import os
import socket
import unittest

from experiments.windows import community_bridge as bridge


_LOCAL = "127.0.0.1"
_LAN = 0x8000


def _wire(payload, *, search=False):
    header = len(payload) | (_LAN if search else 0)
    return header.to_bytes(2, "big") + payload


class _Inbox(asyncio.DatagramProtocol):
    def __init__(self):
        self.packets = asyncio.Queue()

    def connection_made(self, transport):
        self.endpoint = transport
        self.addr = transport.get_extra_info("sockname")

    def datagram_received(self, data, addr):
        self.packets.put_nowait((data, addr))


class CommunityBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clients = []
        loop = asyncio.get_running_loop()
        async with asyncio.timeout(5):
            game, self.game = await loop.create_datagram_endpoint(
                _Inbox, local_addr=(_LOCAL, 0), family=socket.AF_INET)
            self.addCleanup(game.close)
            search, self.search = await loop.create_datagram_endpoint(
                _Inbox, local_addr=(_LOCAL, 0), family=socket.AF_INET)
            self.addCleanup(search.close)
            self.assertNotEqual(self.game.addr, self.search.addr)
            self.hub = bridge.Hub(_LOCAL, self.game.addr, self.search.addr)
            self.addAsyncCleanup(self._shutdown)
            self.server = await asyncio.start_server(self.hub.accept, _LOCAL, 0)
            self.addr = self.server.sockets[0].getsockname()

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell required")
    async def test_powershell_transport_with_loopback_fixtures(self):
        # Replace only the game process and LAN broadcast environment in memory.
        # Use OS ownership checks, a real PowerShell stream, and the actual Hub.
        from experiments.windows import community_client

        loop = asyncio.get_running_loop()
        client, inbox = await loop.create_datagram_endpoint(_Inbox, local_addr=(_LOCAL, 0))
        self.addCleanup(client.close)
        reservations = []
        for _ in range(2):
            sock = self.enterContext(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            sock.bind((_LOCAL, 0))
            reservations.append(sock)
        play, find = [s.getsockname() for s in reservations]
        script = community_client.render()
        for source, target in (
            ("Get-Process -Name Borderlands2", f"Get-Process -Id {os.getpid()}"),
            ("$loop, 17777", f"$loop, {self.addr[1]}"),
            ("$loop, 7777", f"$loop, {play[1]}"),
            ("[Net.IPAddress]::Any, 14001", f"$loop, {find[1]}"),
            ("if (-not $info.Address.Equals([Net.IPAddress]::Broadcast)",
             "if (-not $info.Address.Equals([Net.IPAddress]::Loopback)"),
        ):
            self.assertEqual(script.count(source), 1)
            script = script.replace(source, target)
        for sock in reservations:
            sock.close()
        shell = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell",
                             "v1.0", "powershell.exe")
        proc = await asyncio.create_subprocess_exec(
            shell, "-NoProfile", "-NonInteractive", "-Command",
            "$ErrorActionPreference='Stop'; & ([scriptblock]::Create([Console]::In.ReadToEnd())) -LocalProbe",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output = bytearray()

        async def watch():
            while line := await proc.stdout.readline():
                output.extend(line)
                if b"Canale pronto" in line:
                    return
            self.fail(output.decode("ascii", "replace"))

        try:
            async with asyncio.timeout(25):
                proc.stdin.write(script.encode("ascii"))
                await proc.stdin.drain()
                proc.stdin.close()
                await watch()
                client.sendto(b"find", find)
                packet, addr = await self.search.packets.get()
                self.assertEqual(packet, b"find")
                # Another occurrence in the body must not trigger a scan or an edit.
                endpoint = socket.inet_aton("192.0.2.50") + (7777).to_bytes(4, "big")
                beacon = bytes(range(16)) + endpoint + b"session-" + endpoint
                self.search.endpoint.sendto(beacon, addr)
                expected = beacon[:16] + socket.inet_aton(_LOCAL) + beacon[20:]
                self.assertEqual((await inbox.packets.get())[0], expected)
                for payload in (b"sample", bytes(range(256)) * 16):
                    client.sendto(payload, play)
                    packet, addr = await self.game.packets.get()
                    self.assertEqual(packet, payload)
                    self.game.endpoint.sendto(payload[::-1], addr)
                    self.assertEqual(await inbox.packets.get(), (payload[::-1], play))
                await self.hub.close()
                self.assertEqual(await proc.wait(), 0)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            output.extend(await proc.stdout.read())
        self.assertIn(b"LAN inviate 1, ricevute 1", output)
        self.assertIn(b"Gioco inviati 2, ricevuti 2", output)

    async def _shutdown(self):
        async with asyncio.timeout(5):
            if hasattr(self, "server"):
                self.server.close()
            # On Python 3.12 wait_closed() also waits for accepted connections.
            await self.hub.close()
            if hasattr(self, "server"):
                await self.server.wait_closed()
            for _, writer in self.clients:
                writer.close()
            await asyncio.gather(*(w.wait_closed() for _, w in self.clients), return_exceptions=True)
            self.assertEqual(self.hub.connections, 0)

    async def _connect(self, hello=b"BL2LAN01"):
        reader, writer = await asyncio.open_connection(*self.addr)
        self.clients.append((reader, writer))
        self.assertEqual(await reader.readexactly(8), hello)
        return reader, writer

    async def _count(self, expected):
        while self.hub.connections != expected:
            await asyncio.sleep(0.005)

    async def _receive(self, udp, expected):
        payload, address = await udp.packets.get()
        self.assertEqual(address[0], _LOCAL)
        self.assertEqual(payload, expected)
        return address

    async def _expect(self, reader, value, *, search=False):
        expected = _wire(value, search=search)
        self.assertEqual(await reader.readexactly(len(expected)), expected)

    async def _discover(self, payload):
        reader, writer = await self._connect()
        writer.write(_wire(payload, search=True))
        await writer.drain()
        addr = await self._receive(self.search, payload)
        self.search.endpoint.sendto(b"found-" + payload, addr)
        await self._expect(reader, b"found-" + payload, search=True)
        return reader, writer

    async def _roundtrip(self, peer, payload):
        reader, writer = peer
        writer.write(_wire(payload))
        await writer.drain()
        addr = await self._receive(self.game, payload)
        self.game.endpoint.sendto(b"reply-" + payload, addr)
        await self._expect(reader, b"reply-" + payload)
        return addr

    async def _mode(self, mode):
        self.server.close()
        await self.hub.close()
        await self.server.wait_closed()
        self.hub = bridge.Hub(_LOCAL, self.game.addr, self.search.addr, beacon_mode=mode)
        self.server = await asyncio.start_server(self.hub.accept, _LOCAL, 0)
        self.addr = self.server.sockets[0].getsockname()

    def test_discovery_only_allows_the_private_vm_or_loopback(self):
        for mode in ("broadcast", "fixed", "shared"):
            # Inspect the production configuration without creating a VM socket.
            discovery = bridge.Hub(beacon_mode=mode).discovery
            self.assertEqual(discovery.address, ("192.0.2.49", 14001))
            self.assertEqual(discovery.endpoint, ("192.0.2.50", 14001))
            for local in ("0.0.0.0", "255.255.255.255", "192.0.2.51"):
                with self.assertRaises(ValueError):
                    bridge.Hub(local, beacon_mode=mode)
            with self.assertRaises(ValueError):
                bridge.Hub(beacon=("192.0.2.50", 14002), beacon_mode=mode)
        with self.assertRaises(ValueError):
            bridge.Hub(beacon_mode="unknown")

    async def test_broadcast_listener_filters_sender_and_keeps_unicast(self):
        async with asyncio.timeout(5):
            await self._mode("broadcast")
            peer = await self._connect()
            self.assertIsNone(self.hub.discovery.bound)
            peer[1].write(_wire(b"find-one", search=True))
            await peer[1].drain()
            source = await self._receive(self.search, b"find-one")
            listener = self.hub.discovery.bound
            self.assertEqual(listener[0], _LOCAL)
            self.assertNotEqual(source, listener)
            # Model the second receive path on loopback. No actual LAN broadcast.
            self.game.endpoint.sendto(b"wrong-port", listener)
            self.search.endpoint.sendto(b"valid-reply", listener)
            await self._expect(peer[0], b"valid-reply", search=True)
            self.assertIsNone(self.hub.discovery.bound)
            other = await self._discover(b"direct-unicast")
            self.assertIsNone(self.hub.discovery.bound)
            self.assertNotEqual(await self._roundtrip(peer, b"one"),
                                await self._roundtrip(other, b"two"))

    async def test_fixed_source_serializes_searches_and_preserves_play(self):
        async with asyncio.timeout(5):
            await self._mode("fixed")
            first, second = await self._connect(), await self._connect()
            first[1].write(_wire(b"query-A", search=True))
            await first[1].drain()
            a = await self._receive(self.search, b"query-A")
            self.assertEqual(a, self.hub.discovery.bound)
            second[1].write(_wire(b"query-B", search=True))
            await second[1].drain()
            await asyncio.sleep(0.03)
            self.assertTrue(self.search.packets.empty())
            self.assertEqual(a, self.hub.discovery.bound)
            self.game.endpoint.sendto(b"wrong-port", a)
            self.search.endpoint.sendto(b"reply-A", a)
            await self._expect(first[0], b"reply-A", search=True)
            b = await self._receive(self.search, b"query-B")
            self.assertEqual(b, self.hub.discovery.bound)
            game_a = await self._roundtrip(first, b"while-searching")
            self.search.endpoint.sendto(b"reply-B", b)
            await self._expect(second[0], b"reply-B", search=True)
            self.assertIsNone(self.hub.discovery.bound)
            self.assertNotEqual(game_a, await self._roundtrip(second, b"independent"))

    async def test_close_cancels_active_and_queued_discovery(self):
        async with asyncio.timeout(5):
            for mode in ("broadcast", "fixed", "shared"):
                await self._mode(mode)
                peers = [await self._connect() for _ in range(2)]
                for _, writer in peers:
                    writer.write(_wire(b"search", search=True))
                    await writer.drain()
                await self._receive(self.search, b"search")
                self.assertIsNotNone(self.hub.discovery.bound)
                await self.hub.close()
                self.assertIsNone(self.hub.discovery.bound)
                self.assertFalse(self.hub.discovery.lock.locked())
                for reader, _ in peers:
                    self.assertEqual(await reader.read(1), b"")
                self.assertTrue(self.search.packets.empty())

    async def test_four_guests_fifth_refused_then_one_replacement(self):
        async with asyncio.timeout(5):
            guests = [await self._connect() for _ in range(4)]
            self.assertEqual(self.hub.connections, 4)
            for i, (_, writer) in enumerate(guests):
                writer.write(_wire(bytes([i]), search=True))
                await writer.drain()
            # Reply in reverse order. A single shared "last peer" would mix guests.
            search_peers = {}
            for _ in guests:
                packet, addr = await self.search.packets.get()
                self.assertEqual(addr[0], _LOCAL)
                search_peers[packet] = addr
            self.assertEqual(len(set(search_peers.values())), 4)
            for i in reversed(range(4)):
                self.search.endpoint.sendto(b"result" + bytes([i]), search_peers[bytes([i])])
            for i, (reader, writer) in enumerate(guests):
                await self._expect(reader, b"result" + bytes([i]), search=True)
                writer.write(_wire(b"game" + bytes([i])))
                await writer.drain()
            game_peers = {}
            for _ in guests:
                packet, addr = await self.game.packets.get()
                self.assertEqual(addr[0], _LOCAL)
                game_peers[packet] = addr
            self.assertEqual(len(set(game_peers.values())), 4)
            for i in (2, 0, 3, 1):
                self.game.endpoint.sendto(b"answer" + bytes([i]), game_peers[b"game" + bytes([i])])
            for i, (reader, _) in enumerate(guests):
                await self._expect(reader, b"answer" + bytes([i]))

            rejected, _ = await self._connect(b"BL2FULL!")
            self.assertEqual(await rejected.read(1), b"")
            self.assertEqual(self.hub.connections, 4)
            departing = guests[1][1]
            departing.close()
            await departing.wait_closed()
            await self._count(3)
            guests[1] = await self._discover(b"new")
            self.assertEqual(self.hub.connections, 4)
            active = set()
            for i, peer in enumerate(guests):
                addr = await self._roundtrip(peer, b"later" + bytes([i]))
                if i != 1:
                    self.assertEqual(addr, game_peers[b"game" + bytes([i])])
                active.add(addr)
            self.assertEqual(len(active), 4)

    async def test_fragmented_header_consecutive_frames_and_payload_boundaries(self):
        async with asyncio.timeout(5):
            reader, writer = await self._connect()
            frame = _wire(bytes(range(256)) * 16, search=True)
            for segment in (frame[:1], frame[1:2], frame[2:17], frame[17:]):
                writer.write(segment)
                await writer.drain()
                await asyncio.sleep(0.005)
            addr = await self._receive(self.search, frame[2:])
            self.search.endpoint.sendto(b"\0", addr)
            await self._expect(reader, b"\0", search=True)
            bodies = (b"\x00", b"\x80\xff\x00", bytes(reversed(range(256))) * 16)
            writer.write(b"".join(_wire(body) for body in bodies))
            await writer.drain()
            addresses = [await self._receive(self.game, body) for body in bodies]
            self.assertEqual(len(set(addresses)), 1)
            for body in bodies:
                self.game.endpoint.sendto(body, addresses[0])
                await self._expect(reader, body)
            self.assertTrue(self.search.packets.empty())

    async def test_invalid_or_truncated_first_frame_never_reaches_udp(self):
        async with asyncio.timeout(5):
            for data in (b"\x00\x00", b"\x80\x00", b"\x90\x01", _wire(b"too-early"),
                         b"\x80", b"\x80\x03ab"):
                with self.subTest(data=data):
                    reader, writer = await self._connect()
                    writer.write(data)
                    await writer.drain()
                    if data in (b"\x80", b"\x80\x03ab"):
                        writer.write_eof()
                    self.assertEqual(await reader.read(1), b"")
                    await self._count(0)
            self.assertTrue(self.search.packets.empty())
            self.assertTrue(self.game.packets.empty())

    async def test_game_frame_validation_is_per_connection(self):
        async with asyncio.timeout(5):
            survivor = await self._discover(b"survivor")
            for data in (_wire(b"second-search", search=True), b"\x00\x00", b"\x10\x01"):
                with self.subTest(data=data):
                    reader, writer = await self._discover(b"leaving")
                    writer.write(data)
                    await writer.drain()
                    self.assertEqual(await reader.read(1), b"")
                    await self._count(1)
                    await self._roundtrip(survivor, b"still-playing")
                    self.assertTrue(self.search.packets.empty())
                    self.assertTrue(self.game.packets.empty())

    async def test_shutdown_releases_active_and_waiting_clients(self):
        async with asyncio.timeout(5):
            active = await self._discover(b"active")
            await self._roundtrip(active, b"one")
            waiting = await self._connect()
            self.server.close()
            await self.hub.close()
            await self.server.wait_closed()
            self.assertEqual(self.hub.connections, 0)
            for reader, _ in (active, waiting):
                self.assertEqual(await reader.read(1), b"")
