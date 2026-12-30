# BL2 Dedicated Linux

## Ingresso LAN con campagna e DLC

**Ingresso LAN riuscito. Caricamento del personaggio errato.** L'ospite ha trovato la sessione dopo l'avvio normale di SHiFT. Il server ha registrato `PostLogin` con un giocatore remoto e zero giocatori locali. Sul PC il personaggio selezionato al livello 51 è comparso al livello 1 senza equipaggiamento né missioni. Usare soltanto un personaggio di prova e un backup verificato. La [scheda del collaudo](INGRESSO-LAN.md) riporta i risultati e i limiti.

La [verifica a server vuoto](PROVA-CAMPAGNA.md) ha confermato 36 contenuti accettati, UVHM OP 0 e 16 stati di missione con i relativi obiettivi. Per provare l'ingresso di un singolo PC autorizzato usare l'opzione specifica `--campaign-guest`. La vecchia opzione `--guest` da sola rimane incompatibile con la diagnostica DLC.

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --broadcast \
  --dlc-trace --refresh-before-travel --init-compatibility \
  --reference-save "$SAVE" --world-seed --campaign-guest
```

`SAVE` indica il percorso privato di Save0001.sav. Il laboratorio legge e verifica il file prima di avviare il gioco. Con un ospite trasmette al motore solo modalità, livello di riferimento e diario delle missioni supportate. Il prefisso vuoto resta privo del salvataggio host. Il server imposta UVHM e lascia al motore il calcolo del livello dei nemici. I nuovi progressi non vengono salvati dal prototipo.

Il canale dedicato al PC si apre dopo due letture concordi del diario, la conferma di 36 voci accettate e 21 pacchetti di compatibilità, la verifica della LAN e l'assenza di controller o personaggi locali. Attendere `link=ready`. Avviare BL2 normalmente sul PC, attendere SHiFT, selezionare LAN, avviare il client PowerShell già configurato e poi una sola ricerca. Usare un personaggio di prova. Il limite complessivo del laboratorio con ospite è di 795 secondi dal lancio di Steam, inclusi caricamento e ricerca. Terminare la partita prima della scadenza.

La presenza della lobby e il traffico UDP non dimostrano l'ingresso. Verificare `PostLogin`, il conteggio dei giocatori, l'avanzamento del tempo e lo stato del diario dopo l'ingresso. I controlli successivi leggono il mondo senza applicare di nuovo il salvataggio. I file generati nelle cartelle di prova sono privati e vanno esclusi da Git.

Laboratorio sperimentale per verificare se la versione Windows di Borderlands 2 può ospitare un client originale su Ubuntu, senza GPU dedicata e senza giocatore locale. Il progetto usa Steam e Proton. Lo sviluppo di un eseguibile Linux nativo è fuori dalla prova iniziale.

**Test precedente alla correzione DLC.** Il passaggio dal menu a Windshear Waste con `ServerTravel` ha avviato `Glacial_P` con `NetMode=1`, zero giocatori locali e limite di un ospite. Il client originale ha trovato la partita LAN con 0/1 giocatori, poi ha visualizzato `dlgDlcCompatMismatch` al tentativo di ingresso. Il laboratorio funziona separatamente da [BL2 Mod Server](https://github.com/calanchidiskelos/bl2-mod).

## Prime osservazioni

| Verifica | Esito |
| --- | --- |
| Ubuntu 24.04 x86_64, Proton 10, Steam AppID 49520 build 9218157 | Avvio riuscito in rete isolata con il client Steam già autorizzato |
| Eseguibile originale avviato senza Steam in un prefisso vuoto | Inizializzazione Steam non riuscita, uscita con codice 3 del gioco |
| Richiesta di avvio | `server Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1` ricevuta dal gioco |
| UDP 7777 | Osservata nella rete del laboratorio per almeno 103,4 secondi tra il primo e l’ultimo campione positivo della seconda prova |
| Mondo registrato dal motore con `-forcelogflush` | `menumap.TheWorld`, nessun ingresso in `Interlude_P` |
| Secondo avvio dallo stesso client Steam | Steam ha atteso il processo esistente. Nessun secondo client avviato |
| Mappa iniziale forzata in configurazione | Errore durante il caricamento con `Interlude_P` e `Glacial_P`. Riprodotto anche senza UnrealSDK su `Interlude_P` |
| Cambio mappa dopo l’avvio del menu | Transizione da `menumap` a `ExampleEntry` e poi a `Glacial_P`. Prima prova con UDP 7777 per 113 secondi e orologio di gioco in avanzamento |

Il primo controllo automatico ha dato esito negativo perché richiedeva sempre `CommittedPersistentLevel`. I campioni registrati mostrano che nel passaggio diretto il mondo stesso è `Glacial_P`, con sette voci di streaming e quel campo nullo. La valutazione ora distingue i due percorsi. I test coprono anche i casi di caricamento incompleto, errore e mondo errato.

## Test locali

Per eseguire i test bastano Python 3.12 e la libreria standard. Questi comandi non avviano né Steam né il gioco.

```sh
python3 -B -m unittest -v
python3 -B -I lab.py --help
```

## Ambiente per la prova reale

Il laboratorio presuppone un’installazione **privata e inattiva** della fase 2B, con utente non privilegiato UID 1000, systemd utente, Bubblewrap, Xvfb, Openbox, runtime i386 e x86_64, Steam già autorizzato, gioco regolarmente acquistato e Steam Cloud disattivato per BL2. Il percorso dell’installazione è il primo argomento. Nella disposizione usata in prova è `../phase2b`.

- `home/.steam/debian-installation/steamapps` contiene il gioco, il manifesto e Proton 10.0. Il profilo di partenza usa `-NoLauncher`.
- `os/` contiene le librerie e i programmi del laboratorio. `session/` contiene i file utente e il riferimento all’unità transitoria del client privato.
- Per `steam-watch` e `steam-travel` servono i componenti UnrealSDK già installati e il loro inventario locale `sdk/inventory.json`. La sonda legge gli eventi sul thread di gioco. Le mod della partita precedente restano escluse.

| Modalità di `lab.py` | Scopo |
| --- | --- |
| `check` | Verifica isolamento, librerie, display virtuale e prefisso Wine |
| `server`, `lan` | Prove diagnostiche del processo originale senza client Steam |
| `steam-lan` | Avvio con Steam offline e gioco senza SDK |
| `steam-map` | Impostazioni mappa in una copia temporanea senza UnrealSDK |
| `steam-watch` | Stesso percorso con osservazione UnrealSDK |
| `steam-travel` | Avvio dal menu, una richiesta di cambio mappa solo in modalità dedicata senza giocatori |

Il limite esterno è di 145 secondi senza Steam, 250 con Steam, 330 con controllo manuale del menu e 860 con ospite, inclusa la chiusura. La rete contiene solo il loopback privato. Il profilo con Steam usa al massimo 2 vCPU e 4 GiB di memoria, senza swap per il gruppo. I limiti di prova non indicano la capacità in partita.

Il gioco è montato in sola lettura. Ogni avvio con Steam usa un nuovo prefisso Proton nella cartella locale `trial-*`. Le cartelle di prova rimangono disponibili localmente per le diagnosi. **Steam può aggiornare cache e impostazioni della propria home privata.** Non usare la home Steam del desktop, non avviare sessioni concorrenti e non pubblicare l’ambiente di prova.

## Quando considerare riuscita una prova

1. Il log deve mostrare la mappa richiesta oppure `Loader` con il giusto livello confermato dalla sonda. Nel primo caso, se il livello persistente è nullo, la sonda deve riconoscere il mondo esatto, lo streaming e l’assenza di cambi in corso.
2. Servono almeno dieci secondi consecutivi con BL2 e UDP 7777, tempo di gioco crescente, `WillowCoopGameInfo`, `NetMode=1`, zero giocatori locali e limite di un ospite. Occorre osservare il server vuoto.
3. Il primo ingresso richiede anche `PostLogin` con un giocatore dopo lo stato vuoto. Il client originale deve confermare movimento e spari. I contatori di pacchetti da soli non verificano l’ingresso.

## Ricerca dal menu dopo l'avvio di SHiFT

Per la verifica locale usare

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover
```

In una prova la mappa dedicata era attiva, ma `GetGameSettings` non trovava una sessione. L'opzione `--discover` verifica il mondo e l'assenza di giocatori, attende 12 secondi di gioco e richiede una sola volta una sessione LAN con `CreateOnlineGame` se la sessione manca. Lascia intatte quelle già presenti. Nel laboratorio il motore ha poi restituito `WillowOnlineGameSettings` con annuncio abilitato, un posto pubblico libero, zero privati e `LanBeaconState=1`. UDP 14001 è rimasta osservabile per 41,2 secondi prima dell'arresto programmato. Questo conferma la preparazione locale dell'annuncio. La visibilità nel menu e il primo ingresso si verificano separatamente.

Per un solo PC autorizzato aggiungere `--guest` al comando precedente. Il laboratorio abilita il canale dopo la verifica della mappa, della sessione attiva e della presenza continua della porta di ricerca per almeno tre secondi. Il campo `lan_ready` indica che la verifica iniziale è riuscita. Il codice di uscita 6 segnala che manca questa conferma. La conferma di ingresso richiede comunque `one_peer`.

1. Preparare `BL2-LAN.ps1` sostituendo `__BL2_HELPER__` con il percorso assoluto di `peer_stdio.py` sulla VPS, come per il client diretto. Usare un percorso affidabile, senza spazi o caratteri speciali.
2. Sul PC Windows avviare BL2 dal pulsante Gioca di Steam. Attendere l'inizializzazione di SHiFT e restare nel menu. Non passare indirizzi o opzioni al gioco.
3. Quando il server è pronto usare in Windows PowerShell `& .\BL2-LAN.ps1 -Login utente@host`. Lo script richiede un solo processo BL2 già avviato, l'host SSH già verificato e la porta locale di gioco libera. Non servono modifiche al firewall. Annullare eventuali richieste di apertura.
4. Dopo «Canale pronto» selezionare LAN in Opzioni di rete e avviare Trova partite. Lo script ascolta temporaneamente su tutte le interfacce IPv4 alla porta UDP 14001. Accetta solo il primo broadcast locale con porta sorgente attribuita a BL2, chiude l'ascolto e restituisce l'eventuale risposta sul loopback. Il gioco usa un canale separato su `127.0.0.1:7777`. Ctrl+C termina il collegamento.

La modalità LAN usa `BL2LAN01`. Il bit alto dell'intestazione di due byte distingue la ricerca dal gioco. I datagrammi originali transitano invariati verso due sole destinazioni fisse nel loopback del laboratorio. I contatori `to_search` e `from_search` misurano il primo tratto, `to_game` e `from_game` misurano il secondo. Non si ricostruiscono annunci né si salvano pacchetti. La riconsegna del broadcast locale, la risposta del motore e la selezione della partita vanno verificate sul sistema reale. Il tunnel è temporaneo e non misura le prestazioni di una LAN diretta.

### Ritorno in broadcast

Nella prima prova dal menu il PC ha aperto la porta 14001. Dopo l'aggiornamento della lista una richiesta è arrivata al laboratorio e nessuna risposta è tornata sul canale. La sessione era attiva e la porta di ricerca è rimasta osservabile per 220,9 secondi. Il primo spazio di rete restituiva `ENETUNREACH` per il broadcast limitato. Questo risultato da solo non identifica la causa del mancato ingresso.

La variante per ricevere anche le eventuali risposte in broadcast usa

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --broadcast --guest
```

`broadcast.py` crea all'interno di Bubblewrap un secondo spazio utente e di rete effimero con il solo loopback. Controlla gli identificativi degli spazi, la mappatura dell'utente e l'assenza di rotte IPv4. Abilita il loopback interno e aggiunge solo in questo spazio la destinazione broadcast `255.255.255.255/32` su `lo`. Prima di avviare D-Bus, Steam e il gioco azzera le capacità Linux e verifica che siano a zero. Non servono privilegi amministrativi sulla VPS. Lo script si interrompe se i controlli falliscono. Richiede `unshare`, `ip` e `setpriv` nel sistema del laboratorio.

La richiesta del PC va sempre a `127.0.0.1:14001`. Il canale accetta solo risposte del gioco su quella porta, al massimo una per richiesta. Il campo `search_reply` distingue il ritorno diretto da quello in broadcast. Il test locale con due datagrammi sintetici ha verificato la separazione fra le due porte e il ritorno in broadcast senza avviare il gioco.

### Risultato sul client Windows originale

Il PC ha avviato il gioco normalmente con Steam e ha eseguito la ricerca LAN dopo l'inizializzazione di SHiFT. Con `--discover --broadcast --guest` una richiesta autentica ha raggiunto il server e una risposta in **broadcast** del gioco è tornata al PC. Il menu ha mostrato una partita con 0/1 giocatori. La selezione della partita ha prodotto 5 datagrammi verso BL2 e 7 nel verso opposto. La sonda non ha osservato `PreLogin`, `Login` o `PostLogin`. Il gioco ha segnalato una versione della patch diversa. La sessione si è chiusa con `dedicated=true`, `lan_ready=true`, `one_peer=false` e codice di prova 5. Steam è uscito con codice 0.

Il messaggio italiano corrisponde a `dlgDlcCompatMismatch` nel file di localizzazione del gioco. Il messaggio generico di versione LAN ha un identificatore distinto. Il confronto SHA-256 dell'eseguibile è riuscito. Anche l'insieme ordinato delle impronte di 21 file `DLC/*/Compat/contver.bin` e 21 file `DLC/*/Compat/Config/WillowDlc.ini` coincide. Il controllo riguarda questi metadati e non verifica i contenuti completi o lo stato dei pacchetti in memoria. Il server Steam è offline nel laboratorio. Non si modificano gli identificativi di compatibilità, le licenze o i controlli di versione.

### Verifica della compatibilità dei contenuti

Con `--discover` la sonda legge due campioni dalle proprietà esposte dall'SDK. Il primo precede la creazione della sessione e il secondo segue l'attivazione, se il motore la conferma in tempo. I campioni restano nel laboratorio. Per ottenere un confronto ripetibile del solo sottoinsieme esaminato sul PC, con il gioco aperto, si può usare in PowerShell

```powershell
$exe = (Get-Process Borderlands2).Path
$root = Split-Path (Split-Path (Split-Path $exe -Parent) -Parent) -Parent
$dlc = Join-Path $root 'DLC'
$files = Get-ChildItem "$dlc\*\Compat\contver.bin","$dlc\*\Compat\Config\WillowDlc.ini" -File
$hashes = @($files | Get-FileHash -Algorithm SHA256 | Select-Object -ExpandProperty Hash | Sort-Object)
$hashes.Count
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $bytes = [Text.Encoding]::ASCII.GetBytes(($hashes -join ''))
    [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','')
} finally { $sha.Dispose() }
```

Il laboratorio ha rilevato 42 file e impronta aggregata `3562E26C923E6F0D362409EA7EB194009ED805C2D9326226C15214FB9CC04944`. Il confronto riguarda l'insieme dei contenuti di questi file, indipendentemente dal percorso. Il codice non esamina le licenze né i salvataggi.

Nella prova dedicata senza ospite a 2,2 e 27,1 secondi di gioco erano presenti sia il gestore dei contenuti sia l'enumeratore. Il secondo campione mostrava la sessione LAN attiva. In entrambi i campioni `DLCBundles`, `NamedDLCCompatibilityBundles`, `AllContent`, `InstalledContent` e `RejectedContent` erano vuoti. I campi `bCanInstallCompatibilityContent` e `bDlcEnumOutstanding` erano falsi. Questo suggerisce di verificare l'inizializzazione ordinaria dei contenuti nel percorso dedicato. Il nesso causale con l'errore del client richiede ancora una prova.

### Rilevamento dei contenuti già presenti

Per ripetere il confronto nel laboratorio usare

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --broadcast --refresh-content
```

In assenza di giocatori, di una sessione preesistente e di altre enumerazioni, `--refresh-content` richiede una volta `RefreshDLC()` al gestore originale prima della creazione della sessione. Viene chiamato solo se gli elenchi iniziali dei contenuti osservati risultano vuoti. Le decisioni di accettazione o rifiuto restano al gioco.

Il primo controllo senza ospite ha trovato 21 voci di compatibilità e 15 voci nell'altro elenco di pacchetti. Il log indica 36 convalide. Dopo 28,1 secondi di gioco il gestore riportava 2 contenuti installati e 34 rifiutati. I soli totali non identificano i pacchetti rifiutati o il motivo. Per l'installazione di riferimento, aggiungendo `--guest` al comando, il collegamento attende anche una sessione attiva con tutte e 21 le voci di compatibilità enumerate e nessuna enumerazione in corso. Questo controllo non attesta che il gioco abbia accettato i pacchetti.

### Confronto dei due ingressi dal menu

| Dato osservato | Sessione LAN | Sessione LAN dopo `RefreshDLC()` |
| --- | --- | --- |
| Server senza giocatore locale, limite di un ospite | Sì | Sì |
| Richieste di ricerca e risposte | 1 e 1 | 1 e 1 |
| Risposta del gioco in broadcast | Sì | Sì |
| Datagrammi di gioco verso il server e verso il PC | 5 e 7 | 5 e 7 |
| Evento `PreLogin` o `PostLogin` osservato | No | No |
| Esito sul PC | `dlgDlcCompatMismatch` | Stesso errore |

Durante il secondo ingresso il controllo precedente all'apertura del canale confermava 21 voci di compatibilità rilevate, 2 contenuti installati e 34 rifiutati. Entrambe le prove si sono chiuse con codice 5 e Steam è uscito con codice 0. Le stesse quantità di pacchetti non dimostrano che i messaggi fossero identici. Non ne vengono conservati i contenuti.

Le prove successive hanno confrontato [l'inizializzazione al menu](CONFRONTO-DLC.md) e [l'avvio dedicato con compatibilità esplicita](PROVA-CAMPAGNA.md).

## Prova storica con indirizzo all'avvio

Avviare prima il controllo locale con `python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P`. Soltanto per una sessione autorizzata con un ospite aggiungere `--guest`. In questa modalità, una volta verificato lo stato del mondo, il processo apre un socket Unix nella cartella privata `peer-runtime`. La prova termina alla chiusura del canale o alla scadenza.

Sul PC ospite usare la copia del file `BL2-Client.ps1` preparata per la VPS. Il sorgente contiene il segnaposto `__BL2_HELPER__` che va sostituito in fase di preparazione con il percorso assoluto di `peer_stdio.py`. Il programma accetta `-Login utente@host` e l’eventuale `-Port`. Richiede OpenSSH di Windows, un host già verificato e lo stesso utente non privilegiato del laboratorio. L’autenticazione è gestita da SSH.

Il client associa un solo mittente UDP locale su `127.0.0.1:17777`. Il canale SSH usa lo standard input e lo standard output del solo comando previsto. Il processo isolato scambia i datagrammi unicamente con BL2 su `127.0.0.1:7777` nella propria rete. Non vengono create regole di rete né salvati contenuti dei pacchetti. Il trasporto tramite SSH può introdurre ritardi, quindi il test riguarda la compatibilità. Per l’ingresso si prova l’[indirizzo IP come argomento di avvio](https://www.pcgamingwiki.com/wiki/Borderlands_2), senza garanzie per la modalità dedicata.

Su Windows eseguire il client già configurato dalla prima finestra PowerShell. All’apparire di «Canale pronto», nella seconda finestra con Steam aperto e BL2 chiuso, il comando di prova è

```powershell
& (Get-ItemPropertyValue 'HKCU:\Software\Valve\Steam' -Name SteamExe) -applaunch 49520 '127.0.0.1:17777?bIsLanMatch=true' -NoLauncher -log -forcelogflush
```

Il primo tentativo ha scambiato 10 datagrammi dal PC e 101 dal server. Nel secondo tentativo il server ha elaborato `PreLogin` senza completare `Login` o `PostLogin`. Il PC ha segnalato una disconnessione SHiFT. Versione 8639 e changelist 2863302 coincidono nei due registri. La coincidenza non prova la compatibilità dell’intera sessione. La versione aggiornata del client attende fino a 40 secondi in caso di reset UDP locale e permette al gioco di riprendere il dialogo.

L’opzione sperimentale `--lan-ip` è disponibile solo con `steam-travel`. Usa il driver IP di riserva già indicato dalla configurazione di UE3 ed estende la diagnostica `DevNet` nella copia temporanea. Mantiene disabilitato il registro dettagliato del traffico. Trattare tutti i registri grezzi come privati. La sonda riporta esclusivamente se i campi di errore di `PreLogin` risultano valorizzati, quando esposti dall’SDK.

Con il driver IP il terzo tentativo ha raggiunto ancora `PreLogin` con `ErrorMessage` vuoto, senza completare l’ingresso. Il PC ha inviato 11 datagrammi e il server ha risposto con 103. Il cambio di driver non ha risolto l’errore di SHiFT.

Il riepilogo distingue `dedicated` e `one_peer`. Per le modalità Steam il codice di uscita 0 indica che le evidenze richieste sono presenti. Il codice 2 indica mancato avvio del gioco, 3 indica evidenza insufficiente e 4 segnala un problema di chiusura del client. Dopo le prove è stato aggiunto il codice 5 per le sessioni `--guest` che raggiungono la modalità dedicata senza completare l’ingresso di un giocatore. `check` restituisce 0 quando il controllo dell’ambiente riesce.

Il repository contiene soltanto sorgenti del laboratorio, documentazione e test. Nessun eseguibile commerciale, asset, profilo, salvataggio, registro o dato di accesso viene distribuito.

### Riferimenti

La [documentazione sui parametri di UE3](https://docs.unrealengine.com/udk/Three/CommandLineArguments.html) e la [panoramica di rete di UE3](https://docs.unrealengine.com/udk/Three/NetworkingOverview.html) descrivono il motore. Il supporto effettivo nella versione commerciale di BL2 richiede conferma sperimentale. La [FAQ di Aspyr](https://support.aspyr.com/hc/en-us/articles/360020727692-Borderlands-2-Linux-FAQ) illustra i limiti di compatibilità tra edizioni native.

Per l'esperimento LAN si vedano [OnlineGameInterfaceImpl di UDK](https://wiki.beyondunreal.com/UE3%3AOnlineGameInterfaceImpl_%28UDK%29) per la creazione asincrona e [Winsock](https://learn.microsoft.com/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse) per i limiti della condivisione di una porta.
