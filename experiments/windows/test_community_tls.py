"""Exercise the actual TLS listener using a transient, test-only local issuer."""
import asyncio
import datetime
from pathlib import Path
import socket
import ssl
import tempfile
import unittest

from experiments.windows import community_bridge as bridge

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:
    x509 = None


def _pair(directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    chain, private = directory / "cert.pem", directory / "key.pem"
    chain.write_bytes(cert.public_bytes(pem))
    private.write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return chain, private


class TransportPolicyTests(unittest.TestCase):
    def test_no_external_plaintext_or_wildcard(self):
        self.assertIsNone(bridge.server_context("127.0.0.1", None, None, False))
        for args in (("0.0.0.0", "cert", "key", True), ("192.0.2.49", "cert", "key", True),
                     ("192.0.2.60", None, None, True), ("192.0.2.60", None, None, False),
                     ("127.0.0.1", "cert", "key", False), ("0.0.0.0", None, None, False)):
            with self.assertRaises(ValueError):
                bridge.server_context(*args)

    def test_clients_cannot_choose_a_udp_destination(self):
        for addr in ("127.0.0.2", "192.0.2.55", "0.0.0.0"):
            with self.assertRaises(ValueError):
                bridge.Hub(game=(addr, 7777))


@unittest.skipIf(x509 is None, "cryptography required only for the ephemeral TLS test certificate")
class TLSRoundTripTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_tls_and_two_game_channels(self):
        # The example address is checked by the policy only. The test binds loopback.
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cert, key = _pair(directory)
        context = bridge.server_context("192.0.2.60", cert, key, True)
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        client = ssl.create_default_context(cafile=str(cert))
        loop = asyncio.get_running_loop()
        local = "127.0.0.1"
        services = []
        for _ in range(2):
            s = self.enterContext(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            s.bind((local, 0))
            s.setblocking(False)
            services.append(s)
        game, search = services
        hub = bridge.Hub(local, game.getsockname(), search.getsockname())
        server = await asyncio.start_server(hub.accept, local, 0, ssl=context)
        writers = []
        try:
            async with asyncio.timeout(12):
                port = server.sockets[0].getsockname()[1]
                for i in range(5):
                    reader, writer = await asyncio.open_connection(local, port, ssl=client, server_hostname="localhost")
                    writers.append(writer)
                    hello = await reader.readexactly(8)
                    if i == 4:
                        self.assertEqual(hello, b"BL2FULL!")
                        break
                    self.assertEqual(hello, b"BL2LAN01")
                    for sock, channel in ((search, 0x8000), (game, 0)):
                        data = bytes([i]) + b"roundtrip"
                        prefix = (channel | len(data)).to_bytes(2, "big")
                        writer.write(prefix + data)
                        await writer.drain()
                        payload, peer = await loop.sock_recvfrom(sock, 4097)
                        self.assertEqual(payload, data)
                        await loop.sock_sendto(sock, payload, peer)
                        self.assertEqual(await reader.readexactly(2 + len(data)), prefix + data)
                self.assertEqual(hub.connections, 4)
        finally:
            server.close()
            for writer in writers:
                writer.close()
            await hub.close()
            await server.wait_closed()
            await asyncio.gather(*(w.wait_closed() for w in writers), return_exceptions=True)
