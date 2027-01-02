"""Export the verified standalone Windows client for Caustic Caverns."""

import argparse
import hashlib
from pathlib import Path


# Pin the bytes of the build tested with Windows PowerShell, including BOM and CRLF.
_SHA256 = "105fa8869a17db8080f070b99936bc0beb373fc6dc50004a4315c5586bf014b1"
_SCRIPT = r"""#requires -Version 5.1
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

$games = @(Get-Process -Name Borderlands2 -ErrorAction SilentlyContinue)
if ($games.Count -ne 1) { throw 'Apri una sola istanza di Borderlands 2 con SHiFT.' }
$game = $games[0]
if ($game.HasExited) { throw 'Il gioco risulta chiuso.' }

# Nessuna risoluzione di nomi o interrogazione di sistemi remoti.
# Per ogni IPv4 locale registra solo il relativo indirizzo di broadcast.
$broadcasts = @{}
foreach ($nic in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($nic.OperationalStatus -ne [Net.NetworkInformation.OperationalStatus]::Up) { continue }
    foreach ($entry in $nic.GetIPProperties().UnicastAddresses) {
        if ($entry.Address.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) { continue }
        $bytes = $entry.Address.GetAddressBytes()
        $mask = $entry.IPv4Mask.GetAddressBytes()
        for ($i = 0; $i -lt 4; $i++) {
            $bytes[$i] = $bytes[$i] -bor (255 -bxor $mask[$i])
        }
        $broadcasts[$entry.Address.ToString()] = [Net.IPAddress]::new($bytes)
    }
}

# Verifica la porta nella tabella UDP IPv4 locale senza passare da CIM.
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

# Solo la risposta LAN indica al gioco dove inviare i datagrammi.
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

# Riceve solo un broadcast prodotto dalla macchina locale e dal gioco.
function Read-GameSearch([Net.Sockets.Socket] $Listener) {
    if (-not $Listener.Poll(0, [Net.Sockets.SelectMode]::SelectRead)) { return }
    $data = [byte[]]::new(65535)
    [Net.EndPoint]$sender = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0)
    $flags = [Net.Sockets.SocketFlags]::None
    $info = New-Object Net.Sockets.IPPacketInformation
    $n = $Listener.ReceiveMessageFrom($data, 0, $data.Length, [ref]$flags, [ref]$sender, [ref]$info)
    if ($n -lt 1 -or $n -gt 4096 -or $sender.Port -eq 7777) { return }
    $key = $sender.Address.ToString()
    if (-not $broadcasts.ContainsKey($key)) { return }
    if (-not (Test-GamePort $sender.Port)) { return }
    if (-not $info.Address.Equals([Net.IPAddress]::Broadcast) -and
        (-not $info.Address.Equals($broadcasts[$key]) -or $info.Address.Equals($sender.Address))) {
        if (-not $script:unexpected) {
            Write-Host 'BL2 ha inviato un pacchetto locale senza broadcast verificabile. Nessun inoltro.'
            $script:unexpected = $true
        }
        return
    }
    return [PSCustomObject]@{ Buffer = $data; Length = $n; SourcePort = $sender.Port }
}

$udp = $listener = $reply = $tcp = $stream = $peer = $null
$sent = $received = $dropped = $queries = $answers = 0L
$clock = [Diagnostics.Stopwatch]::StartNew()
$script:unexpected = $false
$observedPort = $false
$nextCheck = 0.0
$loop = [Net.IPAddress]::Loopback
$ipv4 = [Net.Sockets.AddressFamily]::InterNetwork
try {
    # Inizializza il provider locale prima della breve ricerca nel menu.
    [void](Test-GamePort 14001)
    $udp = [Net.Sockets.UdpClient]::new($ipv4)
    $udp.Client.ExclusiveAddressUse = $true
    $udp.Client.SendTimeout = 500
    $udp.Client.Bind([Net.IPEndPoint]::new($loop, 7777))
    $tcp = [Net.Sockets.TcpClient]::new($ipv4)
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

    # Una sola lettura per volta. Ogni blocco puo' arrivare in piu' frammenti.
    $buffer = [byte[]]::new(4096)
    $stage = 'ready'
    $need = 8
    $have = 0
    $partStart = 0.0
    $read = $stream.ReadAsync($buffer, 0, $need)
    $receive = $null
    $write = $null
    $flushing = $false
    $isQuery = $false
    $lan = $false
    $searchPort = 0
    $lastPacket = $readyAt = $writeStart = 0.0

    while ($true) {
        if ($game.HasExited) { Write-Host 'Gioco chiuso.'; break }
        $now = $clock.Elapsed.TotalSeconds
        if ($stage -eq 'ready') {
            if ($now -gt 90) { throw 'Il servizio non ha risposto entro 90 secondi.' }
        } elseif ($answers -eq 0) {
            if ($now - $readyAt -gt 180) { throw 'Ricerca LAN non completata entro 3 minuti.' }
        } elseif ($now - $lastPacket -gt 90) {
            throw 'Nessun traffico di gioco da 90 secondi.'
        }
        if ($partStart -gt 0 -and $now - $partStart -gt 15) {
            throw 'Datagramma TCP incompleto da oltre 15 secondi.'
        }
        if ($null -ne $write -and $now - $writeStart -gt 15) {
            throw 'Scrittura TCP bloccata da oltre 15 secondi.'
        }
        [Threading.Tasks.Task[]] $tasks = @($read)
        if ($null -ne $receive) { $tasks += $receive }
        if ($null -ne $write) { $tasks += $write }
        [void][Threading.Tasks.Task]::WaitAny($tasks, 50)

        if ($read.IsCompleted) {
            $count = $read.GetAwaiter().GetResult()
            if ($count -eq 0) {
                if ($stage -eq 'ready') { throw 'TCP chiuso prima del segnale BL2LAN01.' }
                if ($stage -ne 'header' -or $have -ne 0) { throw 'Datagramma troncato alla chiusura TCP.' }
                Write-Host 'Il servizio ha chiuso il collegamento.'
                break
            }
            if ($partStart -eq 0) { $partStart = $clock.Elapsed.TotalSeconds }
            $have += $count
            if ($have -eq $need) {
                switch ($stage) {
                    'ready' {
                        $hello = [Text.Encoding]::ASCII.GetString($buffer, 0, 8)
                        if ($hello -ceq 'BL2FULL!') { throw 'Server pieno. Riprova tra poco.' }
                        if ($hello -cne 'BL2LAN01') {
                            throw 'Risposta iniziale del servizio non valida.'
                        }
                        $listener = [Net.Sockets.Socket]::new($ipv4, [Net.Sockets.SocketType]::Dgram, [Net.Sockets.ProtocolType]::Udp)
                        $listener.ExclusiveAddressUse = $false
                        $listener.SetSocketOption([Net.Sockets.SocketOptionLevel]::Socket, [Net.Sockets.SocketOptionName]::ReuseAddress, $true)
                        $listener.SetSocketOption([Net.Sockets.SocketOptionLevel]::IP, [Net.Sockets.SocketOptionName]::PacketInformation, $true)
                        $listener.ReceiveTimeout = 500
                        $listener.Bind([Net.IPEndPoint]::new([Net.IPAddress]::Any, 14001))
                        $readyAt = $clock.Elapsed.TotalSeconds
                        Write-Host 'Canale pronto. Avvia una ricerca LAN nel menu di Borderlands 2.'
                        $stage = 'header'
                        $need = 2
                        $partStart = 0.0
                    }
                    'header' {
                        $lan = ([int]$buffer[0] -band 128) -ne 0
                        $need = (([int]$buffer[0] -band 127) * 256) + [int]$buffer[1]
                        if ($need -lt 1 -or $need -gt 4096) { throw 'Lunghezza TCP non valida.' }
                        $stage = 'body'
                    }
                    'body' {
                        if ($lan -and $searchPort -ne 0 -and $answers -eq 0) {
                            # La socket condivisa e' gia' chiusa. Il gioco riceve
                            # sulla sua porta da una sorgente loopback distinta.
                            $cache.Remove($searchPort)
                            if (-not (Test-GamePort $searchPort)) {
                                throw 'Il gioco ha chiuso la porta di ricerca LAN.'
                            }
                            Set-LoopbackEndpoint $buffer $need
                            $reply = [Net.Sockets.UdpClient]::new($ipv4)
                            $reply.Client.Bind([Net.IPEndPoint]::new($loop, 0))
                            $reply.Client.SendTimeout = 500
                            [void]$reply.Send($buffer, $need, [Net.IPEndPoint]::new($loop, $searchPort))
                            $reply.Close()
                            $reply = $null
                            $answers++
                            $lastPacket = $clock.Elapsed.TotalSeconds
                            $receive = $udp.ReceiveAsync()
                            Write-Host 'Risposta LAN inoltrata. Se la partita compare, selezionala.'
                        } elseif (-not $lan -and $null -ne $peer) {
                            if (Test-GamePort $peer.Port) {
                                [void]$udp.Send($buffer, $need, $peer)
                                $received++
                                $lastPacket = $clock.Elapsed.TotalSeconds
                            } else { $dropped++ }
                        } else { $dropped++ }
                        $stage = 'header'
                        $need = 2
                        $partStart = 0.0
                    }
                }
                $have = 0
            }
            $read = $stream.ReadAsync($buffer, $have, ($need - $have))
        }

        if ($null -ne $write) {
            if (-not $write.IsCompleted) { continue }
            [void]$write.GetAwaiter().GetResult()
            if (-not $flushing) {
                $write = $stream.FlushAsync()
                $flushing = $true
                continue
            }
            if ($isQuery) {
                $queries++
                Write-Host 'Richiesta LAN del gioco inoltrata.'
            } else {
                $sent++
                $receive = $udp.ReceiveAsync()
            }
            $write = $null
        }

        if ($null -ne $listener) {
            $packet = Read-GameSearch $listener
            if ($null -eq $packet) {
                if (-not $observedPort -and $now -ge $nextCheck) {
                    $nextCheck = $now + 1.5
                    if (Test-GamePort 14001) {
                        $observedPort = $true
                        Write-Host 'BL2 ha aperto la porta di ricerca LAN 14001.'
                    }
                }
                continue
            }
            $searchPort = $packet.SourcePort
            $listener.Close()
            $listener = $null
            $size = $packet.Length
            $isQuery = $true
        } elseif ($null -ne $receive -and $receive.IsCompleted) {
            try {
                $packet = $receive.GetAwaiter().GetResult()
            } catch {
                $problem = $_.Exception.GetBaseException()
                if ($problem -is [Net.Sockets.SocketException] -and
                    $problem.SocketErrorCode -eq [Net.Sockets.SocketError]::ConnectionReset) {
                    Write-Host 'Il gioco ha chiuso la porta UDP locale (10054).'
                    break
                }
                throw
            }
            $source = $packet.RemoteEndPoint
            $size = $packet.Buffer.Length
            $valid = ($size -ge 1 -and $size -le 4096 -and $source.Port -ne 7777 -and
                $source.Address.Equals($loop))
            $valid = ($valid -and ($null -eq $peer -or $peer.Equals($source)) -and
                (Test-GamePort $source.Port))
            if (-not $valid) {
                $dropped++
                $receive = $udp.ReceiveAsync()
                continue
            }
            if ($null -eq $peer) {
                $peer = $source
                Write-Host 'Collegamento UDP del gioco rilevato.'
            }
            $receive = $null
            $isQuery = $false
        } else { continue }

        $lastPacket = $writeStart = $clock.Elapsed.TotalSeconds
        $frame = [byte[]]::new($size + 2)
        $frame[0] = $size -shr 8
        if ($isQuery) { $frame[0] = $frame[0] -bor 128 }
        $frame[1] = $size -band 255
        [Array]::Copy($packet.Buffer, 0, $frame, 2, $size)
        $flushing = $false
        $write = $stream.WriteAsync($frame, 0, $frame.Length)
    }
} finally {
    if ($null -ne $listener) { $listener.Close() }
    if ($null -ne $reply) { $reply.Close() }
    if ($null -ne $udp) { $udp.Close() }
    try {
        if ($null -ne $stream) { $stream.Dispose() }
    } finally {
        if ($null -ne $tcp) { $tcp.Close() }
    }
    Write-Host ('Durata {0:N1} s | LAN inviate {1}, ricevute {2} | Gioco inviati {3}, ricevuti {4} | Scartati {5}' -f
        $clock.Elapsed.TotalSeconds, $queries, $answers, $sent, $received, $dropped)
}
"""


def _verified_bytes() -> bytes:
    data = _SCRIPT.replace("\n", "\r\n").encode("utf-8-sig")
    if hashlib.sha256(data).hexdigest() != _SHA256:
        raise ValueError("Il client Windows e' cambiato. Verificare prima di esportare.")
    return data


def render() -> str:
    """Return the reviewed PowerShell source with normalized line endings."""
    _verified_bytes()
    return _SCRIPT


def generate(path: Path) -> Path:
    """Create one new script. No server name or executable path is interpolated."""
    path = Path(path)
    if path.suffix.lower() != ".ps1" or ":" in path.name or (path.drive and not path.is_absolute()):
        raise ValueError("Indicare un nuovo file .ps1.")
    data = _verified_bytes()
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
