"""Synthetic export and PowerShell parsing tests. No game, credentials or network."""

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

    def test_export_is_new_standalone_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "BL2-Community.ps1")
            self.assertEqual(client.generate(path), path)
            self.assertEqual(path.read_text(encoding="utf-8-sig"), self.script)
            self.assertEqual(list(path.parent.iterdir()), [path])
            path.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                client.generate(path)
            self.assertEqual(path.read_bytes(), b"existing")
            for other in ("client.txt", "a:stream.ps1"):
                with self.assertRaises(ValueError):
                    client.generate(Path(folder, other))

    def test_changed_template_fails_before_creation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "BL2-Community.ps1")
            original = client._TEMPLATE.read_bytes().replace(b"\r\n", b"\n")
            with patch.object(Path, "read_bytes", return_value=original):
                self.assertEqual(client.render(), self.script)
            with patch.object(Path, "read_bytes", return_value=original + b"# unexpected\n"):
                with self.assertRaises(ValueError):
                    client.generate(path)
            self.assertFalse(path.exists())

    def test_udp_guard_ownership_broadcast_and_frame_size_preserved(self):
        source = client._TEMPLATE.read_text(encoding="utf-8")
        for start, end in (("$games = @(", "# Il limite parte"),
                           ("# Riceve solo un broadcast", "$udp = $listener"),
                           ("        $frame = [byte[]]", "        $write = $toSSH")):
            first = source.index(start)
            self.assertIn(source[first:source.index(end, first)], self.script)
        for required in ("-OwningProcess $game.Id", "$game.HasExited", "if ($games.Count -ne 1)",
                         "$source.Address.Equals($loop)", "$peer.Equals($source)",
                         "(Test-GamePort $source.Port)", "(Test-GamePort $peer.Port)",
                         "if (-not (Test-GamePort $searchPort))", "$loop, 7777", "::Any, 14001",
                         "if ($need -lt 1 -or $need -gt 4096)", "$listener.Close()", "$udp.Close()"):
            self.assertIn(required, self.script)

    def test_transport_and_service_admission(self):
        for excluded in ("SSH", "$Login", "__BL2_HELPER__", "Start-Process", "ProcessStartInfo",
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
        shell = Path(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/powershell.exe")
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", check],
                                input=self.script.encode("ascii"), capture_output=True, timeout=30,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, (result.stderr + result.stdout).decode(errors="replace"))
