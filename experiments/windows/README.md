# Borderlands 2 su Windows · Caustic Caverns

Questa guida prepara un **server dedicato Windows senza personaggio dell’host** su una macchina fisica con Hyper-V. Il processo di Borderlands 2 gira nella macchina virtuale (VM) in modalità server. L’host fisico continua a gestire la VM anche quando questa è isolata.

| Funzione | Stato |
| --- | --- |
| Caustic Caverns con quattro posti LAN | Verificati l’avvio a vuoto e l’ingresso di un ospite di livello 50 tramite il ponte locale. Quattro ingressi simultanei restano da provare. |
| Partita pubblica online, accessibile dal gioco senza LAN | Obiettivo del progetto. Sul dedicato `StartProcess` ha restituito `false` e Spark non ha completato TMS. La partita non compare nel matchmaking SHiFT. [Diagnosi online](SPARK.md). |

Per approfondire rete, mappe e sincronizzazione, consulta i [27 collegamenti per il progetto](RISORSE.md) o apri il [PDF originale](Borderlands2_Link_Server.pdf).

## Caustic Caverns a mappa fissa

L’unica mappa giocabile è **Caustic Caverns** (`Caverns_P`). `MenuMap` e `Loader` servono all’inizializzazione. Il profilo `caverns4` carica sette strati della mappa e conserva il diario di riferimento. Prima di annunciare la partita, [FixedTravel](fixed_travel.py) registra sei controlli sulle richieste di viaggio e cambio di mappa. Se la registrazione fallisce, l’annuncio si ferma.

Il terminale può ancora mostrare destinazioni perché il diario conserva 73 stazioni. Restano da provare i blocchi con giocatori reali al terminale e alle uscite di zona. L’uscita personale al menu rimane disponibile.

## Grafica per i test

Per ridurre il carico durante le prove, soprattutto quando il PC del giocatore ospita anche la VM, usare queste impostazioni nel **client di Borderlands 2**.

| Impostazione | Valore consigliato |
| --- | --- |
| Modalità e risoluzione | In finestra, **720 × 576** |
| Dettagli grafici, texture e PhysX | Al minimo |
| Ombre dinamiche | Disattivate |
| Limite di fotogrammi | 30 FPS |

Se il menu non propone 720 × 576, chiudere il gioco. In Steam aprire **Libreria → Borderlands 2 → Proprietà → Generali → Opzioni di avvio**. Annotare le opzioni esistenti, aggiungere `-Windowed -ResX=720 -ResY=576` e riavviare il gioco. Al termine della prova ripristinare le impostazioni precedenti.

I comandi di avvio del progetto passano già la risoluzione 720 × 576 al **dedicato nella VM** e al client di prova della lobby. Il dedicato funziona senza una finestra di gioco interattiva. Per avviarlo non occorre aprire il menu grafico nella VM.

## 1. Preparare il server fisico e la VM

1. **Sul server fisico** predisporre Windows x64 con Hyper-V, virtualizzazione hardware attiva, accesso alla console indipendente dalla rete e spazio per un checkpoint. Se l’installazione del ruolo richiede un riavvio, pianificarlo prima di iniziare. Lasciare intatta la rete di gestione dell’host.
2. Creare una VM dedicata con Windows Server 2025 x64 con Esperienza desktop, come nel collaudo. Prevedere memoria per Windows, Steam e il processo di gioco, conservando memoria disponibile sull’host. Nel disco della VM devono entrare Windows, **due copie complete del gioco**, i file di lavoro e i registri. La copia di prova viene creata sul volume del profilo Windows.
3. **Nella VM** creare l’utente standard `BL2Test` e accedere al suo desktop. Il percorso richiesto è `C:\Users\BL2Test`, con `Documents` e `AppData\Local` locali, senza sincronizzazione o reindirizzamenti. Usare un profilo nuovo. Il primo avvio richiede che siano assenti sia `Documents\My Games\Borderlands 2` sia eventuali copie di prova `AppData\Local\bl2-empty-*`.
4. Durante la preparazione, con la VM ancora collegata a Internet, installare Windows PowerShell 5.1 se assente, Python 3.12 **x64** disponibile come `python` e le [librerie Visual C++ v14 x86](https://learn.microsoft.com/it-it/cpp/windows/latest-supported-vc-redist?view=msvc-170). Il processo di gioco è a 32 bit. Eseguire i comandi di prova nella sessione standard, senza elevazione.
5. Installare Steam e accedere con un solo account autorizzato a giocare. Disattivare Steam Cloud **solo per Borderlands 2** prima della prova. Installare il gioco originale nella libreria principale di Steam, senza mod. La build verificata è `9218157`, app `49520`, senza il pacchetto Ultra HD. Completare gli eventuali passaggi di licenza in Steam e lasciare il gioco chiuso.
6. Estrarre **tutto** l’archivio del progetto su disco locale, per esempio in `C:\BL2`. La cartella deve contenere `experiments\windows` e i moduli Python alla radice. I sorgenti necessari sono già pronti. Non occorrono Git o strumenti per applicare patch.

### File di ingresso

| Percorso relativo alla radice del progetto | Contenuto |
| --- | --- |
| `input\Save0003.sav` | Riferimento di campagna del dedicato, incluso nello ZIP e nei sorgenti. Non contiene un personaggio giocabile. |
| `input\willow2-sdk.zip` | Archivio originale [Willow2 SDK v3.8](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8). Scaricarlo separatamente e lasciarlo compresso. |

Il [catalogo Willow2 per BL2 e TPS](https://bl-sdk.github.io/willow2-mod-db/) raccoglie istruzioni, FAQ e strumenti per gli sviluppatori. Per questa prova conservare l’installazione Steam originale e usare l’archivio **v3.8** indicato sopra. Lo ZIP v3.8 include già `unrealsdk.dll` e `pyunrealsdk.dll`. Non occorre installare Unreal Engine 3 o scaricare UnrealSDK separatamente. Il programma di avvio verifica il file e prepara una copia separata del gioco. Agli ospiti non servono mod aggiuntive.

Il riferimento viene letto per ricostruire la campagna. Tenerlo fuori da `SaveData` e dalle cartelle Steam. Deve essere un salvataggio PC di livello 50, UVHM OP0, con 287 missioni completate, nessuna attiva e 73 stazioni distinte. L’elenco deve comprendere `Interlude` e `Sanctuary`, con `Sanctuary` come ultima stazione. Questi sono dati del diario. La mappa all’avvio resta Caustic Caverns.

## 2. Isolare la rete prima di avviare il gioco

1. Nella VM passare a **Steam → Vai offline**. Verificare che il client possa ripartire offline nell’account di prova. Spegnere la VM per configurare la scheda.
2. Sul server fisico creare in Gestione Hyper-V un commutatore virtuale **Privato**, riservato a questa sola VM. Collegarvi l’unica scheda della VM e impostarne il MAC statico `02-15-B1-02-50-DD`. Applicare sulla scheda virtuale regole Hyper-V di blocco in entrambe le direzioni per tutto il traffico MAC, IPv4 e IPv6. Verificare le regole dall’host. Mantenere il commutatore senza NAT, inoltri pubblici o connessioni esterne.
3. Accendere la VM dalla console. Nella VM impostare l’unica Ethernet attiva su `192.0.2.50`, maschera `255.255.255.252` (`/30`), senza gateway. Oltre al loopback sono ammessi solo questo IPv4 e gli eventuali IPv6 locali al collegamento. Tornare al desktop standard di `BL2Test` e aprire Steam offline.
4. Verificare che il gioco sia chiuso e le porte UDP `7777` e `14001` libere. Creare sull’host un checkpoint della VM pronta per il primo avvio, prima che il gioco generi il profilo e la copia privata.

Questa configurazione permette al gioco di trovare una scheda Ethernet per l’annuncio LAN. Il programma controlla gli indirizzi nella VM. Lo switch, i filtri Hyper-V e il firewall restano a carico del gestore. La sola selezione LAN nel gioco non garantisce isolamento.

## 3. Verificare i file e la sessione

Aprire Windows PowerShell nella VM come `BL2Test`. Adattare i percorsi e usare la stessa finestra anche per l’avvio.

```powershell
Set-Location -LiteralPath 'C:\BL2'
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2'
$save = Join-Path $PWD.Path 'input\Save0003.sav'
$sdk  = Join-Path $PWD.Path 'input\willow2-sdk.zip'
$inputs = @('--game', $game, '--save', $save, '--sdk', $sdk)

python -I -B -X utf8 experiments/windows/lab_windows.py @inputs --profile caverns4
python -I -B -X utf8 experiments/windows/run_empty.py check-host --private-adapter
```

Il primo comando Python verifica eseguibile, pacchetti, SDK e riferimento. Attendere `observer_compiled=true`, `missing_system_x86=[]`, `missions=287` e `stations=73`. `launched=false` è previsto. Il secondo controllo richiede `blockers=[]`. Il codice 2 segnala requisiti mancanti, il codice 1 un errore di esecuzione. Risolvere gli errori prima di continuare.

`cloud_checked=false` è normale in questa fase. All’avvio il supervisore richiede un solo profilo Steam, `cloudenabled=0` per l’app e nessun salvataggio in cache. Il controllo riconosce anche l’indice `remotecache.vdf` con i 14 riferimenti vuoti previsti per l’account. In caso di blocco usare un profilo di prova pulito. Conservare intatti indice, profili e salvataggi personali.

## 4. Primo avvio

Eseguire nella stessa finestra. Annotare il percorso mostrato prima della copia. La cartella di controllo deve essere nuova e direttamente sotto `%LOCALAPPDATA%`. Il programma la crea da sé.

```powershell
$control = Join-Path $env:LOCALAPPDATA ("BL2-Caverns-" + [guid]::NewGuid().ToString("N"))
Write-Output $control
python -I -B -X utf8 experiments/windows/run_empty.py run-in-disconnected-vm @inputs --serve --private-adapter --control-dir $control --caverns --capacity 4
```

Lasciare aperta questa finestra e mantenere la sessione Windows attiva. Il supervisore prepara una copia privata in `%LOCALAPPDATA%\bl2-empty-*`, ricontrolla l’isolamento e avvia il dedicato nella copia. Dall’avvio del processo attende fino a circa 205 secondi per la conferma iniziale. La verifica comprende il mondo vuoto, la selezione del personaggio, il diario, i DLC, i blocchi di viaggio e le due porte UDP appartenenti allo stesso processo. Se perde l’isolamento, Steam o le protezioni previste, il supervisore interrompe la prova.

## 5. Leggere lo stato e verificare il primo ingresso

Aprire una **seconda finestra** PowerShell nella VM con lo stesso utente. Incollare il percorso di controllo di questa esecuzione, senza virgolette.

```powershell
Set-Location -LiteralPath 'C:\BL2'
$control = Read-Host 'Percorso della cartella di controllo'
$statusFile = Join-Path $control 'status.json'
function Get-CavernsStatus {
    Get-Content -LiteralPath $statusFile -Raw | ConvertFrom-Json
}
$state = Get-CavernsStatus
$state | Select-Object phase, checked_at, pid, ready, heartbeat, occupancy, accepting, players, identities, open_slots, empty
```

Ripetere `Get-CavernsStatus`. `checked_at` è il tempo Unix in secondi e deve avanzare. Il primo avvio passa da `checking` a `copying`, `starting` e `serving`. Prima di collegare un ospite verificare i seguenti valori in due letture recenti.

| Campi | Valori attesi a vuoto |
| --- | --- |
| `phase`, `ready`, `heartbeat` | `serving`, `true`, `true` |
| `occupancy`, `accepting`, `empty` | `open`, `true`, `true` |
| `players`, `identities`, `open_slots` | `0`, `0`, `4` |

Solo dopo la conferma leggere i registri della copia attiva dalla seconda finestra.

```powershell
$state = Get-CavernsStatus
$exe = Get-Item -LiteralPath (Get-Process -Id $state.pid).Path
$observer = Join-Path $exe.Directory.Parent.Parent.FullName 'sdk_mods'
python -I -B -X utf8 experiments/windows/check_dlc.py --observer $observer --caverns
Get-Content -LiteralPath (Join-Path $observer 'join.jsonl') -Tail 1 | ConvertFrom-Json |
    Select-Object join_status, game_state, gri_state
```

Il controllo DLC deve restituire `ready=true`. Prima del primo ingresso attendere `join_status=ready` e `game_state=2`, `gri_state=2`. Questi due valori descrivono la fase di selezione. I posti disponibili si leggono in `open_slots`.

Per un ospite seguire il [collaudo del ponte LAN](COMMUNITY.md). La prova locale usa temporaneamente una rete **interna** limitata all’host `192.0.2.49` e alla VM `192.0.2.50`, con solo il traffico di gioco e ricerca UDP 7777 e 14001 e le risposte necessarie. Non esporre queste porte su Internet. Usare un secondo account autorizzato e una copia di prova del personaggio con backup. Controllare `PostLogin`, livello, arma e scudo. Nel collaudo l’inventario è arrivato circa 154 secondi dopo `PostLogin`. Per gli spari e gli errori di compatibilità consultare le [note tecniche](NOTE-TECNICHE.md).

## 6. Fermare e riavviare

Fare uscire gli ospiti, chiudere il ponte e ripristinare il commutatore privato con tutti i blocchi. Nella seconda finestra richiedere l’arresto solo dopo due letture recenti e distinte a server vuoto. Il file `STOP` agisce sul processo di quella esecuzione. Il supervisore può terminarlo anche se ci sono giocatori.

```powershell
function Stop-EmptyCaverns {
    $previous = 0
    foreach ($attempt in 1, 2) {
        $s = Get-CavernsStatus
        $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $s.checked_at
        if ($s.phase -ne 'serving' -or !$s.heartbeat -or !$s.empty -or
            $s.players -ne 0 -or $s.identities -ne 0 -or
            $age -lt 0 -or $age -gt 15 -or $s.checked_at -le $previous) {
            throw 'Stato incerto o giocatori presenti. Ripetere i controlli.'
        }
        $previous = $s.checked_at
        if ($attempt -eq 1) { Start-Sleep -Seconds 5 }
    }
    New-Item -ItemType File -Path (Join-Path $control 'STOP')
}
Stop-EmptyCaverns
```

Attendere `phase=stopped` con `Get-CavernsStatus` e il ritorno del prompt nella prima finestra. In caso di `failed` leggere il risultato nella prima finestra. La copia e i registri restano nella VM. Steam rimane aperto.

**Riavvio dopo l’ultimo ospite.** Dopo `Logout` la selezione può restare in 4/4 e il rientro può generare un personaggio di livello 1. Riavviare il dedicato a vuoto e verificare di nuovo 2/2. Nella prima finestra, con `$inputs` ancora definito, usare una nuova cartella di controllo.

```powershell
python -I -B -X utf8 experiments/windows/run_empty.py check-host --private-adapter --reuse-trial
```

Procedere solo se `blockers=[]`.

```powershell
$control = Join-Path $env:LOCALAPPDATA ("BL2-Caverns-" + [guid]::NewGuid().ToString("N"))
Write-Output $control
python -I -B -X utf8 experiments/windows/run_empty.py run-in-disconnected-vm @inputs --serve --private-adapter --control-dir $control --caverns --capacity 4 --reuse-trial
```

Ripetere il punto 5 con il **nuovo percorso**. Il riuso richiede una sola copia privata integra, nessun personaggio locale e il profilo temporaneo di 357 byte corrispondente all’indice di Steam. Se la copia o il profilo non superano i controlli, conservare i registri necessari e tornare al checkpoint della VM di prova. Ripartire dal punto 3 senza `--reuse-trial`.
