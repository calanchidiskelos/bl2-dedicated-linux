"""Template and packaging checks. No PowerShell execution or network sockets."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import prepare_lan


SOURCE = Path(__file__).with_name('BL2-LAN.ps1').read_text(encoding='ascii')


def section(start, end):
    offset = SOURCE.index(start)
    return SOURCE[offset:SOURCE.index(end, offset)]


class ReconnectClientTests(unittest.TestCase):
    def test_opt_in_only_after_exchange_with_original_process(self):
        self.assertIn('[switch] $Reconnect,', section('param(', 'Set-StrictMode'))
        gate = section('function Test-ReconnectWindow', 'function Start-GameReconnect')
        for condition in ('$Reconnect -and $handoff.Used -lt $maxHandoffs', '$null -ne $peer',
                          '$sent -gt $handoff.Sent -and $received -gt $handoff.Received',
                          '-not $game.HasExited'):
            self.assertIn(condition, gate)
        self.assertEqual(SOURCE.count('Get-Process -Name Borderlands2'), 1)

    def test_return_requires_explicit_opt_in_and_new_bidirectional_traffic(self):
        self.assertIn('[switch] $RoundTrip\n', section('param(', 'Set-StrictMode'))
        self.assertIn("if ($RoundTrip -and -not $Reconnect) {\n    throw", SOURCE)
        self.assertIn('$maxHandoffs = if ($RoundTrip) { 2 } else { 1 }', SOURCE)
        self.assertIn('Used = 0; Sent = 0L; Received = 0L', SOURCE)
        self.assertEqual(SOURCE.count('$handoff.Used++'), 1)
        self.assertNotIn('$handoff.Used =', SOURCE)
        commit = section('$handoff.Used++', '$peer = $source')
        self.assertIn('$handoff.Sent = $sent', commit)
        self.assertIn('$handoff.Received = $received', commit)
        self.assertIn('$handoff.Until = 0.0', commit)

    def test_fixed_window_not_extended_by_resets_or_replies(self):
        self.assertIn('$clock.Elapsed.TotalSeconds -lt ($handoff.LastSend + 40)', SOURCE)
        self.assertIn('$handoff.Until = $handoff.LastSend + 40', SOURCE)
        self.assertIn('$now -ge $handoff.Until', SOURCE)
        self.assertEqual(SOURCE.count('$handoff.LastSend ='), 1)
        self.assertIn('$handoff.LastSend =', section('if (-not $valid)', '$isQuery = $false\n        } else'))
        self.assertIn('while ($clock.Elapsed.TotalSeconds -lt 715)', SOURCE)

    def test_fresh_two_port_check_old_absent_new_exclusive(self):
        check = section('function Test-ReplacementPort', 'function Read-GameSearch')
        self.assertNotIn('Test-GamePort', check)
        self.assertNotIn('$cache', check)
        for condition in ('$Candidate -in @(7777, 14001, $peer.Port)',
                          "'LocalPort = {0} OR LocalPort = {1}' -f [int]$peer.Port, $Candidate",
                          "Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName MSFT_NetUDPEndpoint -Filter $filter -ErrorAction Stop",
                          'catch { return $false }',
                          '$rows.Count -eq 1 -and $rows[0].LocalPort -eq $Candidate',
                          "$rows[0].LocalAddress -in @('0.0.0.0', '127.0.0.1')",
                          '$rows[0].OwningProcess -eq $game.Id -and (Test-ReconnectWindow)'):
            self.assertIn(condition, check)
        receive = section('$source = $packet.RemoteEndPoint', '$handoff.LastSend =')
        self.assertLess(receive.index('$source.Address.Equals($loop)'),
                        receive.index('Test-ReplacementPort $source.Port'))
        self.assertLess(receive.index('$handoff.Used++'), receive.index('$peer = $source'))
        self.assertIn('$cache.Remove($source.Port)', receive)

    def test_no_forwarding_during_gap_and_no_second_search(self):
        send = section('} elseif (-not $lan', "$stage = 'header'")
        self.assertLess(send.index('$handoff.Until -eq 0'), send.index('$udp.Send('))
        self.assertIn('} else { $dropped++ }', send)
        self.assertIn('$handoff.Until -eq 0 -and (Test-GamePort $source.Port)', SOURCE)
        reset = section('$packet = $receive.GetAwaiter()', '$source = $packet.RemoteEndPoint')
        self.assertIn('if (Start-GameReconnect)', reset)
        self.assertIn('$receive = $udp.ReceiveAsync()', reset)
        self.assertIn('(10054).', reset)
        self.assertIn('break', reset)
        self.assertEqual(SOURCE.count('$listener.Bind('), 1)
        self.assertEqual(SOURCE.count('$udp.Client.Bind('), 1)
        self.assertIn('$udp.Client.Bind([Net.IPEndPoint]::new($loop, 7777))', SOURCE)
        self.assertEqual(SOURCE.count('[Diagnostics.Process]::Start($start)'), 1)


class PrepareClientTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.helper = self.folder / 'peer_stdio.py'
        self.template = self.folder / 'BL2-LAN.ps1'
        self.destination = self.folder / 'client.ps1'
        self.helper.write_bytes(b'')
        self.template.write_bytes(SOURCE.encode('ascii'))
        location = patch.object(prepare_lan, '__file__', str(self.folder / 'prepare_lan.py'))
        location.start()
        self.addCleanup(location.stop)

    def test_exact_private_copy_with_absolute_helper_and_windows_newlines(self):
        self.template.write_bytes(SOURCE.replace('\n', '\r\n').encode('ascii'))
        before = self.template.read_bytes()
        prepare_lan.prepare(self.destination)
        self.assertEqual(self.destination.read_bytes(),
                         before.replace(b'__BL2_HELPER__', str(self.helper).encode('ascii')))
        self.assertEqual(self.template.read_bytes(), before)
        self.assertEqual(self.destination.stat().st_mode & 0o077, 0)

    def test_no_overwrites_or_following_links(self):
        existing = self.folder / 'existing.ps1'
        existing.write_bytes(b'preserve')
        self.destination.symlink_to(existing)
        dangling = self.folder / 'dangling.ps1'
        dangling.symlink_to(self.folder / 'absent')
        for path in (existing, self.destination, dangling):
            with self.subTest(path=path), self.assertRaises(FileExistsError):
                prepare_lan.prepare(path)
        self.assertEqual(existing.read_bytes(), b'preserve')
        self.assertFalse((self.folder / 'absent').exists())

    def test_bad_template_creates_nothing(self):
        for raw in (b'missing', b'__BL2_HELPER__ __BL2_HELPER__', b'__BL2_HELPER__\xff'):
            self.template.write_bytes(raw)
            with self.assertRaises(ValueError):
                prepare_lan.prepare(self.destination)
            self.assertFalse(self.destination.exists())

    def test_missing_and_symlinked_helper(self):
        self.helper.unlink()
        with self.assertRaises(ValueError):
            prepare_lan.prepare(self.destination)
        self.helper.symlink_to(self.template)
        with self.assertRaises(ValueError):
            prepare_lan.prepare(self.destination)
        self.assertFalse(self.destination.exists())

    def test_unsafe_source_or_destination_path(self):
        for name in ('bad name', "bad'quote", 'bad$var', 'bad;command', 'bad`quote', 'bad\nline'):
            bad = self.folder / name
            with self.subTest(name=name), self.assertRaises(ValueError):
                prepare_lan.prepare(bad)
            self.assertFalse(bad.exists())
            bad.mkdir()
            (bad / self.template.name).write_bytes(self.template.read_bytes())
            (bad / self.helper.name).write_bytes(b'')
            with patch.object(prepare_lan, '__file__', str(bad / 'prepare_lan.py')):
                with self.assertRaises(ValueError):
                    prepare_lan.prepare(self.destination)
            self.assertFalse(self.destination.exists())


if __name__ == '__main__':
    unittest.main()
