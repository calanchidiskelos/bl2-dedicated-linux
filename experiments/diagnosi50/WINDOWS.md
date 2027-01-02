# Borderlands 2 · Passaggio al laboratorio Windows

## Da dove ripartire

L’obiettivo del progetto è un dedicato BL2 senza personaggio locale, con la campagna completa in Cacciatore definitivo. Prima prova su Windows in LAN privata con un solo ospite. Il terminale dei viaggi è sperimentale. La pubblicazione su Internet e le prove con più giocatori restano fuori da questa fase.

Il laboratorio Ubuntu è stato chiuso. Questo repository conserva i sorgenti e i risultati delle prove del gioco Windows a 32 bit tramite Proton. Verificare sulla VPS Windows a che punto è il porting del programma di avvio prima di modificarlo. I risultati Linux servono per il confronto.

## Sorgenti e risultati

Ripartire dalla cartella [diagnosi50](README.md) e dal generatore del [profilo di livello 50](../round50/README.md). La base verificata è la revisione [5978dba](https://github.com/calanchidiskelos/bl2-dedicated-linux/commit/5978dba97c60853849ae2aa1837519236a9029c6). Il generatore in questa cartella ricostruisce le varianti diagnostiche su Linux. Le copie di sviluppo prodotte hanno due cartelle, `bl2-round50` per il dedicato e `guest` per il secondo client. Tenere disattivata la simulazione di ritardo per il primo confronto su Windows.

Il repository esclude gioco, SDK binari, account, sessioni, configurazioni Steam, salvataggi, registri grezzi e immagini del desktop. I file PowerShell LAN si appoggiano al servizio Linux. Per avviare il dedicato nativamente su Windows occorre realizzare un nuovo programma di avvio.

## Risorse e primo confronto

Per il solo dedicato con un ospite, una VPS con 16 GB è un punto di partenza ragionevole. Nei tre giri Linux il picco più alto del gruppo del dedicato è stato di 3584 MiB. Con il secondo client sulla stessa VPS il minimo di memoria disponibile osservato è stato di 5907 MiB. Su Windows misurare di nuovo il consumo, soprattutto durante i viaggi. I valori Linux includono gli effetti dei limiti dei gruppi e della cache. Mancano ancora prove con più ospiti.

Per il primo test usare la VPS Windows per il dedicato e un client Steam separato su PC, in LAN privata. Il secondo client e il ponte Linux della vecchia VPS non sono più disponibili. Se si usa un nuovo ponte, misurarne la latenza. Annotare le vCPU disponibili sul sistema.

Queste verifiche facoltative in PowerShell leggono solo versione di Windows, memoria, processori logici, spazio sui dischi locali e adattatore video. Non installano nulla. Eseguirle sulla nuova VPS e conservare i risultati localmente.

```powershell
Get-CimInstance -ClassName Win32_OperatingSystem | Select-Object Caption, Version, OSArchitecture, @{Name='RAM_GiB';Expression={[math]::Round($_.TotalVisibleMemorySize / 1MB, 1)}}, @{Name='Disponibile_GiB';Expression={[math]::Round($_.FreePhysicalMemory / 1MB, 1)}}
Get-CimInstance -ClassName Win32_ComputerSystem | Select-Object NumberOfLogicalProcessors
Get-CimInstance -ClassName Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID, @{Name='Liberi_GiB';Expression={[math]::Round($_.FreeSpace / 1GB, 1)}}
Get-CimInstance -ClassName Win32_VideoController | Select-Object Name
```

Verificare il supporto per il gioco Windows a 32 bit e per la sessione desktop interattiva. Il dedicato di riferimento funziona senza GPU fisica. Se si decide di eseguire anche un client grafico sulla nuova VPS, provarne la compatibilità separatamente. Non copiare le quote Linux di CPU e memoria. Per confrontare i due processi su macchine diverse occorre stimare la differenza tra gli orologi e l'incertezza della rete. Il campionamento locale `CLOCK_MONOTONIC_RAW` di Linux vale solo nella configurazione misurata.

## Se il client segnala una patch diversa

In una prova su Ubuntu, il client vedeva la partita e riceveva `dlgDlcCompatMismatch` prima di `PreLogin`. Il semplice `RefreshDLC()` aveva trovato 21 pacchetti di compatibilità ma il gestore aveva accettato soltanto 2 contenuti su 36. La versione dell’eseguibile e i file dei DLC coincidevano. Su Windows verificare prima le versioni e poi lo stato effettivo del gestore.

1. In `MenuMap` sul dedicato vuoto, attendere che il gestore sia pronto, che le sue liste siano ancora vuote e che non siano in corso altre enumerazioni. Riprendere le condizioni di [dlc_trace.py](../../dlc_trace.py).
2. Nell'inizializzazione del gioco tramite SDK, chiamare una sola volta `engine.DLCManager.RefreshDLC(True, False)`. Sul laboratorio Linux si usavano `--refresh-before-travel --init-compatibility`. Sono opzioni del programma di avvio Linux.
3. Attendere la fine dell'enumerazione. Con la stessa installazione di riferimento, controllare 36 contenuti installati, zero rifiutati, 21 pacchetti di compatibilità, `HasCompatibilityData()` vero e `NeedsCompatibilityPack()` falso. Confrontare con [loader_trial.py](../../loader_trial.py) prima di aprire l'ingresso LAN.

Per i dettagli vedere [il confronto iniziale](../../docs/ORIGINI.md#confronto-dei-due-ingressi-dal-menu) e [la prova con la campagna](../../docs/rapporti/PROVA-CAMPAGNA.md). Questi conteggi riguardano la configurazione provata su Ubuntu.

## Prima prova su una sola mappa

Far scegliere al server The Dust (`Interlude_P`) all'avvio. Tenere disabilitati i cambi di mappa e il rientro automatico. Questo permette di isolare il primo caricamento del personaggio dai problemi osservati durante il viaggio di ritorno.

Con un solo ospite, verificare livello, arma, inventario, movimento e diario. Uscire normalmente, cercare di nuovo la partita LAN e rientrare sulla stessa mappa. Controllare che il processo del dedicato sia rimasto lo stesso e confrontare i salvataggi prima e dopo. Registrare separatamente garage, movimenti di Deathtrap e dialoghi. Un ingresso riuscito da solo non dimostra che questi elementi funzionino.

## Piano di verifica su Windows

1. Aprire il progetto in Codex sulla VPS Windows. Rilevare versione del sistema operativo, CPU, RAM disponibile, spazio su disco, adattatore grafico e sessione desktop. Controllare le installazioni Steam e BL2 senza raccogliere identificativi o credenziali.
2. Usare account di prova separati, accesso gestito dal proprietario, una copia locale dedicata del salvataggio e Cloud di BL2 disattivato per la prova. Conservare una copia precedente alla sessione e verificare separatamente il file originale. Non importare profili Steam, la cartella Proton o dati di accesso dal vecchio host.
3. Per il porting partire da `platform_lab.py`. Ricostruire in un percorso di prova il montaggio degli script per UnrealSDK, la proiezione della campagna e le opzioni di avvio. Il file generato `sdk_mods/__main__.py` può incorporare dati della partita. Mantenerlo privato. Verificare che gioco e SDK siano compatibili. Il solo comando di avvio del gioco non inizializza la campagna.
4. Adattare le dipendenze di sistema in `lab.py`, `inside.py`, `steam_session.py`, `options.py`, `observe.py` e nel trasporto LAN. La prova Linux usa namespace di rete, cgroup, socket Unix, X11 e Proton. Partire con rete privata e accesso limitato al solo ospite di test. Non esporre le porte del gioco su Internet.
5. Convalidare il dedicato vuoto con zero giocatori locali, posto libero, 287 missioni completate, 73 stazioni, mondo in modalità interna 2 e selezione 2/2. Poi avviare un'unica prova con Gaige 50. Non confermare salti di missione o sovrascritture. Annotare processo e ora di avvio del dedicato a ogni tappa.
6. Solo dopo gli ingressi sulla mappa fissa, abilitare i viaggi nel profilo sperimentale e ripetere The Dust → Sanctuary → The Dust sullo stesso processo. Dopo la prima conferma con arma attendere almeno 40 secondi. Alla destinazione attendere due conferme di arma e inventario e almeno 76 secondi di stabilità, anche in tempo simulato. Una nuova ricerca dal menu conta come recupero manuale. Dopo il recupero confrontare la modalità annunciata nella lista con quella interna. Nell’ultima prova la lista indicava «Vero cacciatore».
7. Sul client e sul server annotare per ciascun ingresso i tempi di PreLogin, ClientApplySaveGame, ServerItemSaveGameDataCompleted, ApplyWeaponSaveGameData, ApplyInventorySaveGameData, Destroyed e Logout. Privilegiare un evento esplicito di chiusura inviata o ricevuta nel motore. Confrontare con «Salva ed esci». Evitare di conservare parametri, contenuto di rete e dati personali.

Il profilo sperimentale Linux usa BL2_LAB_RESUME, BL2_SELECTION_RECOVERY, BL2_DELAY_REOPEN e BL2_EARLY_RETURN impostati a 1. Il secondo client usa BL2_PACED_GUEST a 1. La variante anticipata attende circa un secondo dopo la selezione idonea al ritorno automatico a The Dust, mentre il recupero manuale ne attende almeno dieci. Tenere traccia di questa differenza.

## Messaggio per riprendere in Codex

> Prosegui il progetto BL2 sulla VPS Windows. Leggi experiments/diagnosi50/WINDOWS.md e il relativo README.md. Verifica prima lo stato del porting e conserva le modifiche locali. Controlla l’inizializzazione dei DLC e prova un solo ospite a The Dust, senza personaggio host. Verifica uscita e nuovo ingresso sullo stesso processo prima di riattivare i viaggi. Mantieni separati i salvataggi e gli account e usa una rete privata. Lascia a me accessi Steam e conferme di account.
