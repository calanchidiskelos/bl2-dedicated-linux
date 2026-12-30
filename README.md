# BL2 Dedicated Linux

Laboratorio sperimentale per verificare se la versione Windows di Borderlands 2 può ospitare un client originale su Ubuntu, senza GPU dedicata e senza giocatore locale. Il progetto usa Steam e Proton. Lo sviluppo di un eseguibile Linux nativo è fuori dalla prova iniziale.

**Stato attuale — nessun ingresso confermato.** La prova con il comando `server` ha raggiunto il menu principale. Il laboratorio è separato da [BL2 Mod Server](https://github.com/calanchidiskelos/bl2-mod) e si può usare senza avviarne il Monitor.

## Prime osservazioni

| Verifica | Esito |
| --- | --- |
| Ubuntu 24.04 x86_64, Proton 10, Steam AppID 49520 build 9218157 | Avvio riuscito in rete isolata con il client Steam già autorizzato |
| Eseguibile originale avviato senza Steam in un prefisso vuoto | Inizializzazione Steam non riuscita, uscita con codice 3 del gioco |
| Richiesta di avvio | `server Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1` ricevuta dal gioco |
| UDP 7777 | Osservata nella rete del laboratorio per almeno 103,4 secondi tra il primo e l’ultimo campione positivo della seconda prova |
| Mondo registrato dal motore con `-forcelogflush` | `menumap.TheWorld`, nessun ingresso in `Interlude_P` |
| Secondo avvio dallo stesso client Steam | Steam ha atteso il processo esistente. Nessun secondo client avviato |
| Host assente, connessione di un ospite, prestazioni in partita | Da verificare |

I risultati si riferiscono alle prove iniziali. La variante `steam-watch`, le protezioni aggiuntive e il controllo automatico delle evidenze sono stati preparati successivamente. I test sintetici verificano la logica di valutazione. Non sostituiscono un collaudo con il gioco.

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
- Solo per `steam-watch` servono i componenti UnrealSDK già installati e il loro inventario locale `sdk/inventory.json`. La sonda legge gli eventi sul thread di gioco. Le mod della partita precedente restano escluse.

| Modalità di `lab.py` | Scopo |
| --- | --- |
| `check` | Verifica isolamento, librerie, display virtuale e prefisso Wine |
| `server`, `lan` | Prove diagnostiche del processo originale senza client Steam |
| `steam-lan` | Avvio con Steam offline e gioco senza SDK |
| `steam-watch` | Esperimento successivo con sonda e impostazioni della mappa applicate in una copia temporanea |

Il processo ha un limite di 145 secondi senza Steam e 250 secondi con Steam. La rete contiene solo il loopback privato. Non è previsto un accesso esterno. Il profilo con Steam usa al massimo 2 vCPU e 4 GiB di memoria, senza swap per il gruppo. Questi valori sono limiti di prova, non stime di capacità per una partita.

Il gioco è montato in sola lettura. Ogni avvio con Steam usa un nuovo prefisso Proton nella cartella locale `trial-*`. Le cartelle di prova rimangono disponibili localmente per le diagnosi. **Steam può aggiornare cache e impostazioni della propria home privata.** Non usare la home Steam del desktop, non avviare sessioni concorrenti e non pubblicare l’ambiente di prova.

## Quando considerare riuscita una prova

1. Il log deve mostrare che il mondo più recente avviato dal motore è `Interlude_P`. La richiesta sulla riga di comando e la sola presenza di UDP 7777 non bastano.
2. Servono almeno dieci secondi consecutivi con BL2 e UDP 7777, tempo di gioco crescente, `WillowCoopGameInfo`, `NetMode=1`, zero giocatori locali e limite di un ospite. Occorre osservare il server vuoto.
3. Il primo ingresso richiede anche `PostLogin` con un giocatore dopo lo stato vuoto. Va verificato dal client originale che il personaggio possa muoversi, uscire e rientrare senza interrompere il mondo. Il laboratorio iniziale è scollegato dalla rete e non implementa ancora il collegamento al secondo PC.

Il riepilogo distingue `dedicated` e `one_peer`. Per le modalità Steam il codice di uscita 0 indica evidenza di modalità dedicata, 2 indica mancato avvio del gioco, 3 indica evidenza insufficiente e 4 segnala un problema di chiusura del client. Anche con codice 0 occorre verificare separatamente il risultato del client. `check` restituisce 0 quando il controllo dell’ambiente riesce.

Il repository contiene soltanto sorgenti del laboratorio, documentazione e test. Nessun eseguibile commerciale, asset, profilo, salvataggio, registro o dato di accesso viene distribuito.

### Riferimenti

La [documentazione sui parametri di UE3](https://docs.unrealengine.com/udk/Three/CommandLineArguments.html) e la [panoramica di rete di UE3](https://docs.unrealengine.com/udk/Three/NetworkingOverview.html) descrivono il motore. Il supporto effettivo nella versione commerciale di BL2 richiede conferma sperimentale. La [FAQ di Aspyr](https://support.aspyr.com/hc/en-us/articles/360020727692-Borderlands-2-Linux-FAQ) illustra i limiti di compatibilità tra edizioni native.
