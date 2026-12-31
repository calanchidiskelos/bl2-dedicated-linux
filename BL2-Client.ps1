#requires -Version 5.1
<#
.SYNOPSIS
    Collega un solo giocatore locale al servizio BL2 autorizzato via SSH.
.EXAMPLE
    .\BL2-Client.ps1 -Login utente@alias
.EXAMPLE
    .\BL2-Client.ps1 -Login utente@alias -Port 2222
.NOTES
    Usare una console Windows interattiva e un host SSH gia' verificato.
    Attendere il messaggio di disponibilita' prima di collegare il gioco.
    Ctrl+C interrompe la prova. Il limite complessivo e' di 12 minuti.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateLength(3, 286)]
    [string] $Login,

    [ValidatePattern('\A[1-9][0-9]{0,4}\z')]
    [string] $Port
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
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

$udp = $null
$ssh = $null
$peer = $null
$sent = $received = $bytesSent = $bytesReceived = $dropped = 0L
$clock = [Diagnostics.Stopwatch]::StartNew()
try {
    $udp = [Net.Sockets.UdpClient]::new([Net.Sockets.AddressFamily]::InterNetwork)
    $udp.Client.ExclusiveAddressUse = $true
    $udp.Client.SendTimeout = 500
    $udp.Client.Bind([Net.IPEndPoint]::new([Net.IPAddress]::Loopback, 17777))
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
    $udpReset = $false
    $write = $null
    $flushing = $false
    $lastPacket = 0.0
    $size = 0

    # Margine per la chiusura del processo entro i 12 minuti complessivi.
    while ($clock.Elapsed.TotalSeconds -lt 715) {
        $now = $clock.Elapsed.TotalSeconds
        if ($stage -eq 'ready') {
            if ($now -gt 90) { throw 'Il servizio non ha confermato la connessione entro 90 secondi.' }
        } elseif ($udpReset -and $null -eq $peer) {
            if ($now - $lastPacket -gt 40) {
                Write-Host 'BL2 non ha ripreso il traffico UDP locale in 40 secondi.'
                break
            }
        } elseif ($null -eq $peer) {
            if ($now - $lastPacket -gt 180) { throw 'Nessun giocatore locale entro 3 minuti.' }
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
        [void][Threading.Tasks.Task]::WaitAny($tasks, 200)

        if ($read.IsCompleted) {
            $count = $read.GetAwaiter().GetResult()
            if ($count -eq 0) {
                if ($stage -eq 'ready') { throw 'SSH chiuso prima del segnale BL2READY.' }
                if ($stage -ne 'header' -or $have -ne 0) { throw 'Datagramma troncato alla chiusura SSH.' }
                Write-Host 'Il servizio ha chiuso il collegamento.'
                break
            }
            if ($partStart -eq 0) { $partStart = $clock.Elapsed.TotalSeconds }
            $have += $count
            if ($have -eq $need) {
                switch ($stage) {
                    'ready' {
                        if ([Text.Encoding]::ASCII.GetString($buffer, 0, 8) -cne 'BL2READY') {
                            throw 'Risposta iniziale del servizio non valida.'
                        }
                        Write-Host 'Canale pronto. Collega Borderlands 2 a 127.0.0.1:17777.'
                        $lastPacket = $clock.Elapsed.TotalSeconds
                        $receive = $udp.ReceiveAsync()
                        $stage = 'header'
                        $need = 2
                        $partStart = 0.0
                    }
                    'header' {
                        $need = ([int]$buffer[0] * 256) + [int]$buffer[1]
                        if ($need -lt 1 -or $need -gt 4096) { throw 'Lunghezza SSH non valida.' }
                        $stage = 'body'
                    }
                    'body' {
                        if ($null -ne $peer) {
                            [void]$udp.Send($buffer, $need, $peer)
                            $received++
                            $bytesReceived += $need
                            $lastPacket = $clock.Elapsed.TotalSeconds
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

        # Una sola scrittura in corso. L'altro verso continua a funzionare.
        if ($null -ne $write -and $write.IsCompleted) {
            [void]$write.GetAwaiter().GetResult()
            if (-not $flushing) {
                $write = $toSSH.FlushAsync()
                $flushing = $true
            } else {
                $sent++
                $bytesSent += $size
                $write = $null
                $receive = $udp.ReceiveAsync()
            }
        }
        if ($null -ne $receive -and $receive.IsCompleted) {
            try {
                $packet = $receive.GetAwaiter().GetResult()
            } catch {
                $problem = $_.Exception.GetBaseException()
                if ($problem -isnot [Net.Sockets.SocketException] -or
                    $problem.SocketErrorCode -ne [Net.Sockets.SocketError]::ConnectionReset) {
                    throw
                }
                if (-not $udpReset) {
                    Write-Host 'Windows segnala porta UDP locale non raggiungibile (10054). SSH resta attivo per 40 secondi.'
                    $lastPacket = $clock.Elapsed.TotalSeconds
                    $udpReset = $true
                }
                $peer = $null
                $receive = $udp.ReceiveAsync()
                continue
            }
            $source = $packet.RemoteEndPoint
            $size = $packet.Buffer.Length
            if ($size -lt 1 -or $size -gt 4096 -or $source.Port -eq 17777 -or
                -not $source.Address.Equals([Net.IPAddress]::Loopback) -or
                ($null -ne $peer -and -not $peer.Equals($source))) {
                $dropped++
                $receive = $udp.ReceiveAsync()
                continue
            }
            if ($null -eq $peer) {
                $peer = $source
                if ($udpReset) {
                    Write-Host 'Il gioco locale ha ripreso a inviare datagrammi.'
                    $udpReset = $false
                } else {
                    Write-Host 'Primo giocatore locale associato al canale.'
                }
            }
            $lastPacket = $writeStart = $clock.Elapsed.TotalSeconds
            $frame = [byte[]]::new($size + 2)
            $frame[0] = $size -shr 8
            $frame[1] = $size -band 255
            [Array]::Copy($packet.Buffer, 0, $frame, 2, $size)
            $receive = $null
            $flushing = $false
            $write = $toSSH.WriteAsync($frame, 0, $frame.Length)
        }
    }
} finally {
    if ($null -ne $udp) { $udp.Close() }
    if ($null -ne $ssh) {
        try {
            if (-not $ssh.HasExited) {
                $ssh.Kill()
                [void]$ssh.WaitForExit(2000)
            }
        } finally { $ssh.Dispose() }
    }
    Write-Host ('Durata {0:N1} s | Inviati {1} ({2} byte) | Ricevuti {3} ({4} byte) | Scartati {5}' -f
        $clock.Elapsed.TotalSeconds, $sent, $bytesSent, $received, $bytesReceived, $dropped)
}
