"""Synthetic export, PowerShell and loopback UDP ownership checks without the game."""

import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.windows import community_client as client


class ClientExportTests(unittest.TestCase):
    def setUp(self):
        self.script = client.render()
        owner = self.script.index("if (-not ('Bl2Community.UdpOwner' -as [type]))")
        endpoint = self.script.index("function Set-LoopbackEndpoint(")
        search = self.script.index("function Read-GameSearch(")
        self.owner = self.script[owner:endpoint]
        self.endpoint = self.script[endpoint:search]

    def test_export_is_new_standalone_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "BL2-Community.ps1")
            self.assertEqual(client.generate(path), path)
            data = path.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             "105fa8869a17db8080f070b99936bc0beb373fc6dc50004a4315c5586bf014b1")
            self.assertEqual(data, self.script.replace("\n", "\r\n").encode("utf-8-sig"))
            self.assertEqual(path.read_text(encoding="utf-8-sig"), self.script)
            self.assertEqual(list(path.parent.iterdir()), [path])
            path.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                client.generate(path)
            self.assertEqual(path.read_bytes(), b"existing")
            for other in ("client.txt", "a:stream.ps1"):
                with self.assertRaises(ValueError):
                    client.generate(Path(folder, other))

    def test_changed_client_fails_before_creation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "BL2-Community.ps1")
            with patch.object(client, "_SCRIPT", self.script + "# unexpected\n"):
                with self.assertRaises(ValueError):
                    client.render()
                with self.assertRaises(ValueError):
                    client.generate(path)
            self.assertFalse(path.exists())

    def test_udp_guard_ownership_broadcast_and_frame_size_preserved(self):
        self.assertNotIn("Get-NetUDPEndpoint", self.script)
        self.assertEqual(self.script.count("function Test-GamePort("), 1)
        self.assertNotIn("Write-Host", self.owner)
        for required in ("[Bl2Community.UdpOwner]::Owns($game.Id, $Number)", "GetExtendedUdpTable",
                         "if ($Number -ne 14001", "$game.HasExited", "if ($games.Count -ne 1)",
                         "$broadcasts.ContainsKey($key)", "$info.Address.Equals([Net.IPAddress]::Broadcast)",
                         "$n -lt 1 -or $n -gt 4096", "$frame = [byte[]]::new($size + 2)",
                         "$source.Address.Equals($loop)", "$peer.Equals($source)",
                         "(Test-GamePort $sender.Port)",
                         "(Test-GamePort $source.Port)", "(Test-GamePort $peer.Port)",
                         "if (-not (Test-GamePort $searchPort))", "$loop, 7777", "::Any, 14001",
                         "if ($need -lt 1 -or $need -gt 4096)", "$listener.Close()", "$udp.Close()"):
            self.assertIn(required, self.script)

    def test_transport_and_service_admission(self):
        for excluded in ("Start-Process", "ProcessStartInfo",
                         "RemoteCertificateValidationCallback", "ServerCertificateValidationCallback",
                         "715", "$handoff", "$Reconnect", "$RoundTrip", "Invoke-Expression"):
            self.assertNotIn(excluded, self.script)
        self.assertIn("[int] $Port = 17777", self.script)
        self.assertIn("$tcp.ConnectAsync($loop, 17777)", self.script)
        self.assertIn("$tcp.ConnectAsync($Server, $Port)", self.script)
        self.assertIn("[Net.Security.SslStream]::new($tcp.GetStream(), $false)", self.script)
        self.assertIn("AuthenticateAsClientAsync($Server, $certs, $protocols, $true)", self.script)
        self.assertIn("::Tls12", self.script)
        self.assertIn("$hello -ceq 'BL2FULL!'", self.script)
        self.assertIn("$hello -cne 'BL2LAN01'", self.script)
        self.assertLess(self.script.index("AuthenticateAsClientAsync"), self.script.index("$stream.ReadAsync"))
        self.assertLess(self.script.index("BL2LAN01"), self.script.index("$listener.Bind"))
        self.assertIn("$stream.Dispose()", self.script)
        self.assertIn("$tcp.Close()", self.script)

    def test_only_the_lan_response_routes_to_the_local_bridge(self):
        self.assertEqual(self.script.count("function Set-LoopbackEndpoint("), 1)
        call = "Set-LoopbackEndpoint $buffer $need"
        self.assertEqual(self.script.count(call), 1)
        at = self.script.index(call)
        self.assertLess(self.script.index("if (-not (Test-GamePort $searchPort))"), at)
        self.assertLess(at, self.script.index("$reply.Send($buffer, $need,"))
        self.assertLess(at, self.script.index("} elseif (-not $lan -and $null -ne $peer)"))

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell required")
    def test_lan_endpoint_is_fixed_big_endian_and_rejected_without_mutation(self):
        check = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. ([scriptblock]::Create([Console]::In.ReadToEnd()))
$prefix = [byte[]](0..15)
$vm = [byte[]](192,0,2,50)
$short = [byte[]](30,97)
$long = [byte[]](0,0,30,97)
$suffix = [byte[]]($vm + $short + (252..255))
foreach ($port in @($short, $long)) {
    foreach ($extra in @($false, $true)) {
        $packet = [byte[]]($prefix + $vm + $port)
        $expected = [byte[]]($prefix + (127,0,0,1) + $port)
        if ($extra) {
            $packet = [byte[]]($packet + $suffix)
            $expected = [byte[]]($expected + $suffix)
        }
        Set-LoopbackEndpoint $packet $packet.Length
        if ([BitConverter]::ToString($packet) -cne [BitConverter]::ToString($expected)) {
            throw 'Unexpected bytes in translated response'
        }
    }
}
function Assert-Rejected([byte[]] $Packet, [int] $Size) {
    $before = [BitConverter]::ToString($Packet)
    try { Set-LoopbackEndpoint $Packet $Size } catch {
        if ($_.Exception.Message -notlike 'Risposta LAN*') { throw }
        if ([BitConverter]::ToString($Packet) -cne $before) { throw 'Rejected reply mutated' }
        return
    }
    throw 'Unexpected LAN endpoint accepted'
}
Assert-Rejected ($prefix + (192,0,2,49) + $long + $suffix) 34
Assert-Rejected ($prefix + (50,2,0,192) + $short) 22
Assert-Rejected ($prefix + 0 + $vm + $long) 25
Assert-Rejected ($prefix + $vm + (30,98)) 22
Assert-Rejected ($prefix + $vm + (0,0,30,98)) 24
Assert-Rejected ($prefix + $vm + (97,30)) 22
Assert-Rejected ($prefix + $vm + (97,30,0,0)) 24
Assert-Rejected ($prefix + $vm + $short) 21
Assert-Rejected ($prefix + $vm + $long) 23
Assert-Rejected ($prefix + $vm + $long) 25
exit 0
"""
        self._powershell(check, self.endpoint)

    def _powershell(self, check, source):
        shell = Path(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/powershell.exe")
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", check],
                                input=source.encode("ascii"), capture_output=True, timeout=30,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, (result.stderr + result.stdout).decode(errors="replace"))

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell required")
    def test_native_udp_owner_matches_only_live_process_and_port(self):
        # Bind an ephemeral loopback port without sending packets. Load the
        # actual exported function twice, as in a reused PowerShell console.
        check = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$probe = [scriptblock]::Create([Console]::In.ReadToEnd())
. $probe
. $probe
$game = Get-Process -Id $PID
$clock = [Diagnostics.Stopwatch]::StartNew()
$socket = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Loopback, 0))
try {
    $number = $socket.Client.LocalEndPoint.Port
    if (-not (Test-GamePort $number)) { throw 'Owner not recognized' }
    if ([Bl2Community.UdpOwner]::Owns(-1, $number)) { throw 'Invalid owner accepted' }
    foreach ($invalid in @(-1, 0, 65536)) {
        if (Test-GamePort $invalid) { throw 'Invalid port accepted' }
    }
    $game = [pscustomobject]@{Id=$PID; HasExited=$true}
    if (Test-GamePort $number) { throw 'Exited game accepted from cache' }
    $game = [pscustomobject]@{Id=-1; HasExited=$false}
    $cache[14001] = $clock.Elapsed.TotalSeconds + 60
    if (Test-GamePort 14001) { throw 'Cached discovery ownership accepted' }
} finally {
    $socket.Close()
}
$game = Get-Process -Id $PID
$cache[$number] = 0
if (Test-GamePort $number) { throw 'Closed port accepted after cache expiry' }
exit 0
"""
        self._powershell(check, self.owner)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell required")
    def test_windows_powershell_parser_and_parameter_sets(self):
        # Parse everything. Execute only the constant parameter validation
        # prefix, stopping before even the first process or socket lookup.
        check = r"""
$ErrorActionPreference = 'Stop'
$src = [Console]::In.ReadToEnd()
$tokens = $errors = $null
$null = [Management.Automation.Language.Parser]::ParseInput($src, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw $errors[0].Message }
$header = $src.Substring(0, $src.IndexOf('function Wait-ChannelTask'))
$probe = [scriptblock]::Create($header + 'return "$Server|$Port|$LocalProbe"')
if ((& $probe -Server 'bl2.example.org') -cne 'bl2.example.org|17777|False') { throw 'Default port' }
if ((& $probe -Server 'bl2.example.org' -Port 23456) -cne 'bl2.example.org|23456|False') { throw 'Port option' }
if ((& $probe -LocalProbe) -cne '|17777|True') { throw 'Local only' }
foreach ($arg in @('127.0.0.1', 'bl2.example:17777', 'name/path', '-example.com', 'user@host', 'a;b')) {
    try { $null = & $probe -Server $arg } catch { continue }
    throw 'Unexpected hostname accepted'
}
foreach ($bad in @(@{LocalProbe=$true; Server='bl2.example.org'}, @{LocalProbe=$true; Port=1},
                   @{LocalProbe=$false}, @{Server='bl2.example.org'; Port=65536})) {
    try { $null = & $probe @bad } catch { continue }
    throw 'Unexpected parameters accepted'
}
exit 0
"""
        self._powershell(check, self.script)
