#requires -Version 5.1
<#
.SYNOPSIS
    Collega un solo Borderlands 2 gia' aperto alla prova LAN autorizzata.
.EXAMPLE
    .\BL2-LAN.ps1 -Login utente@alias
.EXAMPLE
    .\BL2-LAN.ps1 -Login utente@alias -Port 2222
.EXAMPLE
    .\BL2-LAN.ps1 -Login utente@alias -Reconnect
.EXAMPLE
    .\BL2-LAN.ps1 -Login utente@alias -Reconnect -RoundTrip
.NOTES
    Usare una console Windows interattiva e un host SSH gia' verificato.
    Avviare il gioco normalmente con SHiFT. Attendere prima della ricerca LAN.
    -Reconnect consente un solo cambio di porta del medesimo gioco dopo il viaggio.
    Con -Reconnect -RoundTrip si autorizza anche il ritorno dopo uno scambio di gioco.
    Ctrl+C interrompe la prova. Il limite complessivo e' di 12 minuti.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateLength(3, 286)]
    [string] $Login,

    [ValidatePattern('\A[1-9][0-9]{0,4}\z')]
    [string] $Port,

    [switch] $Reconnect,

    [switch] $RoundTrip
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($RoundTrip -and -not $Reconnect) {
    throw 'Per il ritorno specificare sia -Reconnect sia -RoundTrip.'
}
$maxHandoffs = if ($RoundTrip) { 2 } else { 1 }
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'Questo client richiede Windows.'
}
$label = '[A-Za-z0-9](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9])?'
if ($Login -cnotmatch ('\A[A-Za-z_][A-Za-z0-9._-]{0,31}@(?=.{1,253}\z)' + $label + '(?:\.' + $label + ')*\z')) {
    throw 'Indicare un login nel formato utente@alias, utente@host o utente@IPv4.'
}
$name = $Login.Split('@')[1]
if ($name -cmatch '\A[0-9.]+\z') {
    $ip = $null
    if (-not [Net.IPAddress]::TryParse($name, [ref]$ip) -or $ip.ToString() -cne $name) {
        throw 'Indirizzo IPv4 non valido.'
    }
}

# Evita la ricerca nel PATH e la redirezione System32 sui processi a 32 bit.
$systemDir = [Environment]::SystemDirectory
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $systemDir = Join-Path (Split-Path $systemDir -Parent) 'Sysnative'
}
$sshPath = Join-Path $systemDir 'OpenSSH\ssh.exe'
if (-not [IO.File]::Exists($sshPath)) {
    throw 'Client OpenSSH integrato di Windows non disponibile.'
}
$options = @(
    '-T', '-a', '-x', '-o ClearAllForwardings=yes', '-o Tunnel=no',
    '-o ControlMaster=no', '-o ControlPath=none', '-o PermitLocalCommand=no',
    '-o ProxyCommand=none', '-o EscapeChar=none', '-o IdentityAgent=none',
    '-o StrictHostKeyChecking=yes', '-o UpdateHostKeys=no', '-o ConnectTimeout=15'
)
if ($PSBoundParameters.ContainsKey('Port')) {
    if ([int]$Port -gt 65535) { throw 'La porta SSH deve essere compresa fra 1 e 65535.' }
    $options += '-p ' + $Port
}
$remote = "python3 -I -B '__BL2_HELPER__'"
$start = [Diagnostics.ProcessStartInfo]::new()
$start.FileName = $sshPath
$start.Arguments = ($options -join ' ') + ' ' + $Login + ' "' + $remote + '"'
$start.UseShellExecute = $false
$start.RedirectStandardInput = $true
$start.RedirectStandardOutput = $true
$start.RedirectStandardError = $false
$start.CreateNoWindow = $false


$games = @(Get-Process -Name Borderlands2 -ErrorAction SilentlyContinue)
if ($games.Count -ne 1) { throw 'Apri una sola istanza di Borderlands 2 con SHiFT.' }
$game = $games[0]
if ($game.HasExited) { throw 'Il gioco risulta chiuso.' }
if (-not (Get-Command Get-NetUDPEndpoint -ErrorAction SilentlyContinue)) {
    throw 'Get-NetUDPEndpoint non disponibile. Prova interrotta.'
}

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

# Verifica locale limitata alla porta candidata. Nessun indirizzo nei messaggi.
$cache = @{}
function Test-GamePort([int] $Number) {
    if ($game.HasExited -or $Number -lt 1 -or $Number -gt 65535) { return $false }
    if ($cache.ContainsKey($Number) -and $cache[$Number] -gt $clock.Elapsed.TotalSeconds) {
        return $true
    }
    $owners = @(Get-NetUDPEndpoint -LocalPort $Number -OwningProcess $game.Id -ErrorAction SilentlyContinue)
    if ($owners.Count -eq 0 -or $game.HasExited) { return $false }
    $cache[$Number] = $clock.Elapsed.TotalSeconds + 4
    return $true
}

# Il limite parte dall'ultimo pacchetto del PC. Risposte tardive e reset
# ripetuti non possono prolungarlo. La sessione SSH rimane la stessa.
$handoff = @{ Until = 0.0; LastSend = 0.0; Used = 0; Sent = 0L; Received = 0L }
function Test-ReconnectWindow {
    return ($Reconnect -and $handoff.Used -lt $maxHandoffs -and $null -ne $peer -and
        $sent -gt $handoff.Sent -and $received -gt $handoff.Received -and -not $game.HasExited -and
        $clock.Elapsed.TotalSeconds -lt ($handoff.LastSend + 40) -and
        $clock.Elapsed.TotalSeconds -lt 715)
}

function Start-GameReconnect {
    if (-not (Test-ReconnectWindow)) { return $false }
    if ($handoff.Until -eq 0) {
        $handoff.Until = $handoff.LastSend + 40
        $cache.Remove($peer.Port)
        Write-Host 'Porta del gioco chiusa. Attendo il ritorno di BL2 per massimo 40 secondi.'
    }
    return $true
}

function Test-ReplacementPort([int] $Candidate) {
    if (-not (Test-ReconnectWindow) -or $Candidate -lt 1 -or $Candidate -gt 65535 -or
        $Candidate -in @(7777, 14001, $peer.Port)) { return $false }
    # Un'unica lettura locale, senza cache e senza filtro PID: la vecchia
    # porta deve essere assente e la nuova deve avere un solo proprietario.
    try {
        $filter = 'LocalPort = {0} OR LocalPort = {1}' -f [int]$peer.Port, $Candidate
        $rows = @(Get-CimInstance -Namespace 'root/StandardCimv2' -ClassName MSFT_NetUDPEndpoint -Filter $filter -ErrorAction Stop)
    } catch { return $false }
    return ($rows.Count -eq 1 -and $rows[0].LocalPort -eq $Candidate -and
        $rows[0].LocalAddress -in @('0.0.0.0', '127.0.0.1') -and
        $rows[0].OwningProcess -eq $game.Id -and (Test-ReconnectWindow))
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

$udp = $listener = $reply = $ssh = $peer = $null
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
    Write-Host 'Connessione SSH in corso. Autenticarsi nella console se richiesto.'
    $ssh = [Diagnostics.Process]::Start($start)
    $fromSSH = $ssh.StandardOutput.BaseStream
    $toSSH = $ssh.StandardInput.BaseStream

    # Una sola lettura per volta. Ogni blocco puo' arrivare in piu' frammenti.
    $buffer = [byte[]]::new(4096)
    $stage = 'ready'
    $need = 8
    $have = 0
    $partStart = 0.0
    $read = $fromSSH.ReadAsync($buffer, 0, $need)
    $receive = $null
    $write = $null
    $flushing = $false
    $isQuery = $false
    $lan = $false
    $searchPort = 0
    $lastPacket = $readyAt = $writeStart = 0.0

    while ($clock.Elapsed.TotalSeconds -lt 715) {
        if ($game.HasExited) { Write-Host 'Gioco chiuso.'; break }
        $now = $clock.Elapsed.TotalSeconds
        if ($handoff.Until -gt 0 -and $now -ge $handoff.Until) {
            Write-Host 'BL2 non ha riaperto il collegamento in tempo.'
            break
        }
        if ($stage -eq 'ready') {
            if ($now -gt 90) { throw 'Il servizio non ha risposto entro 90 secondi.' }
        } elseif ($answers -eq 0) {
            if ($now - $readyAt -gt 180) { throw 'Ricerca LAN non completata entro 3 minuti.' }
        } elseif ($now - $lastPacket -gt 90) {
            throw 'Nessun traffico di gioco da 90 secondi.'
        }
        if ($partStart -gt 0 -and $now - $partStart -gt 15) {
            throw 'Datagramma SSH incompleto da oltre 15 secondi.'
        }
        if ($null -ne $write -and $now - $writeStart -gt 15) {
            throw 'Scrittura SSH bloccata da oltre 15 secondi.'
        }
        [Threading.Tasks.Task[]] $tasks = @($read)
        if ($null -ne $receive) { $tasks += $receive }
        if ($null -ne $write) { $tasks += $write }
        [void][Threading.Tasks.Task]::WaitAny($tasks, 50)

        if ($read.IsCompleted) {
            $count = $read.GetAwaiter().GetResult()
            if ($count -eq 0) {
                if ($stage -eq 'ready') { throw 'SSH chiuso prima del segnale BL2LAN01.' }
                if ($stage -ne 'header' -or $have -ne 0) { throw 'Datagramma troncato alla chiusura SSH.' }
                Write-Host 'Il servizio ha chiuso il collegamento.'
                break
            }
            if ($partStart -eq 0) { $partStart = $clock.Elapsed.TotalSeconds }
            $have += $count
            if ($have -eq $need) {
                switch ($stage) {
                    'ready' {
                        if ([Text.Encoding]::ASCII.GetString($buffer, 0, 8) -cne 'BL2LAN01') {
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
                        if ($need -lt 1 -or $need -gt 4096) { throw 'Lunghezza SSH non valida.' }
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
                        } elseif (-not $lan -and $null -ne $peer -and $handoff.Until -eq 0) {
                            if (Test-GamePort $peer.Port) {
                                try {
                                    [void]$udp.Send($buffer, $need, $peer)
                                    $received++
                                    $lastPacket = $clock.Elapsed.TotalSeconds
                                } catch {
                                    $problem = $_.Exception.GetBaseException()
                                    if ($problem -isnot [Net.Sockets.SocketException] -or
                                        $problem.SocketErrorCode -ne [Net.Sockets.SocketError]::ConnectionReset -or
                                        -not (Start-GameReconnect)) { throw }
                                    $dropped++
                                }
                            } else {
                                [void](Start-GameReconnect)
                                $dropped++
                            }
                        } else { $dropped++ }
                        $stage = 'header'
                        $need = 2
                        $partStart = 0.0
                    }
                }
                $have = 0
            }
            $read = $fromSSH.ReadAsync($buffer, $have, ($need - $have))
        }

        if ($null -ne $write) {
            if (-not $write.IsCompleted) { continue }
            [void]$write.GetAwaiter().GetResult()
            if (-not $flushing) {
                $write = $toSSH.FlushAsync()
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
                    if (Start-GameReconnect) {
                        $receive = $udp.ReceiveAsync()
                        continue
                    }
                    Write-Host 'Il gioco ha chiuso la porta UDP locale (10054).'
                    break
                }
                throw
            }
            $source = $packet.RemoteEndPoint
            $size = $packet.Buffer.Length
            $valid = ($size -ge 1 -and $size -le 4096 -and $source.Port -ne 7777 -and
                $source.Address.Equals($loop))
            if ($valid -and $null -ne $peer -and -not $peer.Equals($source)) {
                # La nuova sorgente puo' arrivare anche prima di un 10054.
                $valid = Test-ReplacementPort $source.Port
                if ($valid) {
                    $cache.Remove($peer.Port)
                    $cache.Remove($source.Port)
                    # Anche il ritorno richiede uno scambio in entrambe le
                    # direzioni sulla porta appena convalidata.
                    $handoff.Used++
                    $handoff.Sent = $sent
                    $handoff.Received = $received
                    $handoff.Until = 0.0
                    $peer = $source
                    Write-Host 'Nuova porta di BL2 verificata. Inoltro ripreso.'
                }
            } elseif ($valid) {
                $valid = ($handoff.Until -eq 0 -and (Test-GamePort $source.Port))
            }
            if (-not $valid) {
                $dropped++
                $receive = $udp.ReceiveAsync()
                continue
            }
            if ($null -eq $peer) {
                $peer = $source
                Write-Host 'Collegamento UDP del gioco rilevato.'
            }
            $handoff.LastSend = $clock.Elapsed.TotalSeconds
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
        $write = $toSSH.WriteAsync($frame, 0, $frame.Length)
    }
} finally {
    if ($null -ne $listener) { $listener.Close() }
    if ($null -ne $reply) { $reply.Close() }
    if ($null -ne $udp) { $udp.Close() }
    if ($null -ne $ssh) {
        try {
            if (-not $ssh.HasExited) {
                $ssh.Kill()
                [void]$ssh.WaitForExit(2000)
            }
        } finally { $ssh.Dispose() }
    }
    Write-Host ('Durata {0:N1} s | LAN inviate {1}, ricevute {2} | Gioco inviati {3}, ricevuti {4} | Scartati {5}' -f
        $clock.Elapsed.TotalSeconds, $queries, $answers, $sent, $received, $dropped)
}
