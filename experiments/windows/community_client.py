"""Export a standalone, fixed-map Windows LAN client from the reviewed UDP template."""

import argparse
import hashlib
from pathlib import Path


_TEMPLATE = Path(__file__).resolve().parents[2] / "BL2-LAN.ps1"
_SHA256_LF = "6530dda9e59dbd3d0df7365db8c10e7809b8566e42b7d9a3177a66626fa480ae"

_HEADER = r"""#requires -Version 5.1
<#
.SYNOPSIS
    Collega un solo Borderlands 2 gia' aperto a Caustic Caverns via LAN.
.EXAMPLE
    .\BL2-Community.ps1 -Server bl2.example.org
.EXAMPLE
    .\BL2-Community.ps1 -Server bl2.example.org -Port 17777
.EXAMPLE
    .\BL2-Community.ps1 -LocalProbe
.NOTES
    Avvia BL2 da Steam e attendi il menu e il caricamento dei DLC.
    Scegli il personaggio. Dopo "Canale pronto" usa LAN e Trova partite.
    Lascia questa finestra aperta. Ctrl+C chiude il collegamento.
    Usa -LocalProbe solo per un servizio di prova sullo stesso PC.
#>
[CmdletBinding(DefaultParameterSetName = 'Remote')]
param(
    [Parameter(Mandatory = $true, Position = 0, ParameterSetName = 'Remote')]
    [ValidateLength(1, 253)]
    [string] $Server,

    [Parameter(ParameterSetName = 'Remote')]
    [ValidateRange(1, 65535)]
    [int] $Port = 17777,

    [Parameter(Mandatory = $true, ParameterSetName = 'Local')]
    [switch] $LocalProbe
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'Questo client richiede Windows.'
}
if ($PSCmdlet.ParameterSetName -eq 'Local') {
    if (-not $LocalProbe) { throw 'Per la prova locale specificare -LocalProbe.' }
} else {
    $label = '[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
    if ($Server -cnotmatch ('\A' + $label + '(?:\.' + $label + ')*\z') -or
        [Uri]::CheckHostName($Server) -ne [UriHostNameType]::Dns -or $Server -match '\A[0-9.]+\z') {
        throw 'Indicare il nome DNS del server, senza protocollo o porta.'
    }
}

function Wait-ChannelTask([Threading.Tasks.Task] $Task) {
    $limit = $clock.Elapsed.TotalSeconds + 15
    while (-not $Task.IsCompleted) {
        if ($game.HasExited) { throw 'Gioco chiuso.' }
        if ($clock.Elapsed.TotalSeconds -ge $limit) { throw 'Tempo di connessione esaurito.' }
        Start-Sleep -Milliseconds 50
    }
    [void]$Task.GetAwaiter().GetResult()
}

"""

# The Windows client must check ownership while the short-lived search socket is
# still open. Keep this replacement separate from the pinned cross-platform lab.
_UDP_OWNER = r"""# Verifica la porta nella tabella UDP IPv4 locale senza passare da CIM.
if (-not ('Bl2Community.UdpOwner' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace Bl2Community {
    public static class UdpOwner {
        [DllImport("iphlpapi.dll")]
        private static extern uint GetExtendedUdpTable(
            [Out] byte[] buf, ref int length, bool ordered, int family, int table, uint reserved);
        public static bool Owns(int pid, int port) {
            int length = 16384;
            for (int attempt = 0; attempt < 3 && length >= 4 && length <= 4194304; ++attempt) {
                byte[] buf = new byte[length];
                // AF_INET, UDP_TABLE_OWNER_PID. Retry only on ERROR_INSUFFICIENT_BUFFER.
                uint result = GetExtendedUdpTable(buf, ref length, false, 2, 1, 0);
                if (result == 122) continue;
                if (result != 0 || length < 4 || length > buf.Length) return false;
                int count = BitConverter.ToInt32(buf, 0);
                if (count < 0 || count > (length - 4) / 12) return false;
                // Each IPv4 owner row has address, network-order port and PID.
                for (int i = 4; i < 4 + 12 * count; i += 12) {
                    if (port == (buf[i + 4] << 8 | buf[i + 5]) &&
                        BitConverter.ToInt32(buf, i + 8) == pid) return true;
                }
                return false;
            }
            return false;
        }
    }
}
'@
}
$cache = @{}
function Test-GamePort([int] $Number) {
    if ($game.HasExited -or $Number -lt 1 -or $Number -gt 65535) { return $false }
    if ($Number -ne 14001 -and $cache.ContainsKey($Number) -and
        $cache[$Number] -gt $clock.Elapsed.TotalSeconds) { return $true }
    if (-not [Bl2Community.UdpOwner]::Owns($game.Id, $Number) -or $game.HasExited) { return $false }
    $cache[$Number] = $clock.Elapsed.TotalSeconds + 1
    return $true
}

"""

_LAN_ENDPOINT = r"""# Solo la risposta LAN indica al gioco dove inviare i datagrammi.
# Accetta esclusivamente 192.0.2.50:7777 in ordine di rete all'offset 16.
function Set-LoopbackEndpoint([byte[]] $Packet, [int] $Length) {
    if ($null -eq $Packet -or $Length -lt 22 -or $Length -gt 4096 -or $Length -gt $Packet.Length -or
        $Packet[16] -ne 192 -or $Packet[17] -ne 0 -or $Packet[18] -ne 2 -or $Packet[19] -ne 50) {
        throw 'Risposta LAN con indirizzo inatteso o incompleta.'
    }
    $port16 = $Packet[20] -eq 0x1E -and $Packet[21] -eq 0x61
    $port32 = ($Length -ge 24 -and $Packet[20] -eq 0 -and $Packet[21] -eq 0 -and
        $Packet[22] -eq 0x1E -and $Packet[23] -eq 0x61)
    if (-not ($port16 -or $port32)) { throw 'Risposta LAN con porta inattesa o incompleta.' }
    [Array]::Copy([byte[]](127, 0, 0, 1), 0, $Packet, 16, 4)
}

"""

_TRANSPORT = """    $tcp = [Net.Sockets.TcpClient]::new($ipv4)
    $tcp.NoDelay = $true
    if ($LocalProbe) {
        Write-Host 'Prova locale su 127.0.0.1 senza TLS.'
        Wait-ChannelTask ($tcp.ConnectAsync($loop, 17777))
        $stream = $tcp.GetStream()
    } else {
        Write-Host 'Verifica del certificato del server in corso.'
        Wait-ChannelTask ($tcp.ConnectAsync($Server, $Port))
        $stream = [Net.Security.SslStream]::new($tcp.GetStream(), $false)
        $protocols = [Security.Authentication.SslProtocols]::Tls12
        if ([Enum]::GetNames([Security.Authentication.SslProtocols]) -contains 'Tls13') {
            $protocols = $protocols -bor [Security.Authentication.SslProtocols]::Tls13
        }
        $certs = [Security.Cryptography.X509Certificates.X509CertificateCollection]::new()
        Wait-ChannelTask ($stream.AuthenticateAsClientAsync($Server, $certs, $protocols, $true))
        if (-not $stream.IsAuthenticated -or -not $stream.IsEncrypted) {
            throw 'Connessione TLS non confermata.'
        }
    }

"""


def render() -> str:
    """Keep local-process checks, broadcast discovery and frame handling in sync."""
    data = _TEMPLATE.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != _SHA256_LF:
        raise ValueError("Il modello BL2-LAN.ps1 e' cambiato. Verificare prima di esportare.")
    source = data.decode("utf-8")

    def section(start, end):
        begin = source.index(start)
        return source[begin:source.index(end, begin)]

    # Keep one local owner and one source port for the entire fixed-map session.
    body = _HEADER + section("$games = @(", "if (-not (Get-Command Get-NetUDPEndpoint") + "\n"
    body += section("# Nessuna risoluzione", "# Verifica locale limitata") + _UDP_OWNER + _LAN_ENDPOINT
    body += section("# Riceve solo un broadcast", "$udp = $listener")
    body += "$udp = $listener = $reply = $tcp = $stream = $peer = $null\n"
    body += section("$sent = $received", "    Write-Host 'Connessione SSH") + _TRANSPORT
    body += section("    # Una sola lettura", "    while ($clock.Elapsed.TotalSeconds -lt 715)")
    body += "    while ($true) {\n"
    body += section("        if ($game.HasExited) { Write-Host", "        if ($handoff.Until")
    body += section("        if ($stage -eq 'ready')", "                        if ([Text.Encoding]::ASCII")
    body += """                        $hello = [Text.Encoding]::ASCII.GetString($buffer, 0, 8)
                        if ($hello -ceq 'BL2FULL!') { throw 'Server pieno. Riprova tra poco.' }
                        if ($hello -cne 'BL2LAN01') {
"""
    reply_socket = "                            $reply = [Net.Sockets.UdpClient]::new($ipv4)"
    body += section("                            throw 'Risposta iniziale", reply_socket)
    body += "                            Set-LoopbackEndpoint $buffer $need\n"
    body += section(reply_socket, "                        } elseif (-not $lan")
    body += """                        } elseif (-not $lan -and $null -ne $peer) {
                            if (Test-GamePort $peer.Port) {
                                [void]$udp.Send($buffer, $need, $peer)
                                $received++
                                $lastPacket = $clock.Elapsed.TotalSeconds
                            } else { $dropped++ }
"""
    body += section("                        } else { $dropped++ }\n                        $stage", "                    if (Start-GameReconnect)")
    body += section("                    Write-Host 'Il gioco ha chiuso", "            if ($valid -and $null -ne $peer")
    body += """            $valid = ($valid -and ($null -eq $peer -or $peer.Equals($source)) -and
                (Test-GamePort $source.Port))
"""
    body += section("            if (-not $valid) {\n                $dropped++", "            $handoff.LastSend")
    body += section("            $receive = $null\n            $isQuery = $false", "    if ($null -ne $ssh) {")
    body += """    try {
        if ($null -ne $stream) { $stream.Dispose() }
    } finally {
        if ($null -ne $tcp) { $tcp.Close() }
    }
"""
    body += source[source.index("    Write-Host ('Durata"):]
    return body.replace("$fromSSH", "$stream").replace("$toSSH", "$stream").replace("SSH", "TCP")


def generate(path: Path) -> Path:
    """Create one new script. No server name or executable path is interpolated."""
    path = Path(path)
    if path.suffix.lower() != ".ps1" or ":" in path.name or (path.drive and not path.is_absolute()):
        raise ValueError("Indicare un nuovo file .ps1.")
    data = render().replace("\n", "\r\n").encode("utf-8-sig")
    with path.open("xb") as output:
        output.write(data)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path, help="Nuovo file .ps1 da trasferire al PC di gioco")
    args = parser.parse_args()
    try:
        generate(args.output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print("Client LAN creato.")
