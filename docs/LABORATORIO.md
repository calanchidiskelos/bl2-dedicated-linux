# Laboratorio Linux e collegamento LAN

[Stato del progetto](../README.md) · [Rapporti](rapporti/README.md)

Eseguire i comandi dalla radice dei sorgenti. Per la migrazione del server consultare la [guida Windows](../experiments/diagnosi50/WINDOWS.md).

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

In questa versione di base il gruppo Steam ha un limite di 2 vCPU e 4 GiB senza swap. Le [varianti di livello 50](../experiments/diagnosi50/README.md) hanno impostazioni proprie. La rete del laboratorio usa il loopback privato.

### Durata massima

Il limite esterno di [lab.py](../lab.py) include la chiusura del laboratorio. La prima condizione applicabile ha priorità.

| Modalità | Secondi |
| --- | ---: |
| LAN normale con ospite | 2280 |
| Recupero a The Dust | 1360 |
| Ospite con conto alla rovescia originale | 990 |
| Altri ingressi con ospite | 860 |
| Andata e ritorno a vuoto con intervallo di pulizia esteso | 575 |
| Altre prove di andata e ritorno a vuoto | 450 |
| Sola verifica della lista | 420 |
| Menu o riconnessione al terminale | 330 |
| Altri avvii con Steam | 250 |
| Avvii senza Steam | 145 |

Il gioco è montato in sola lettura. Ogni avvio con Steam usa un nuovo prefisso Proton nella cartella locale `trial-*`. Le cartelle di prova rimangono disponibili localmente per le diagnosi. **Steam può aggiornare cache e impostazioni della propria home privata.** Non usare la home Steam del desktop, non avviare sessioni concorrenti e non pubblicare l’ambiente di prova.

## Quando considerare riuscita una prova

1. Il log deve mostrare la mappa richiesta oppure `Loader` con il giusto livello confermato dalla sonda. Nel primo caso, se il livello persistente è nullo, la sonda deve riconoscere il mondo esatto, lo streaming e l’assenza di cambi in corso.
2. Servono almeno dieci secondi consecutivi con BL2 e UDP 7777, tempo di gioco crescente, `WillowCoopGameInfo`, `NetMode=1`, zero giocatori locali e limite di un ospite. Occorre osservare il server vuoto.
3. Il primo ingresso richiede anche `PostLogin` con un giocatore dopo lo stato vuoto. Il client originale deve confermare movimento e spari. I contatori di pacchetti da soli non verificano l’ingresso.

Il riepilogo distingue `dedicated` e `one_peer`. Per le modalità Steam il codice di uscita 0 indica che le evidenze richieste sono presenti. Il codice 2 indica mancato avvio del gioco, 3 indica evidenza insufficiente e 4 segnala un problema di chiusura del client. Dopo le prove è stato aggiunto il codice 5 per le sessioni `--guest` che raggiungono la modalità dedicata senza completare l’ingresso di un giocatore. `check` restituisce 0 quando il controllo dell’ambiente riesce.

## Client LAN su Windows

La procedura seguente collega un ospite dal PC al dedicato Linux. Per i cambi di mappa seguire anche le [opzioni di riconnessione](VIAGGI.md#andata-e-ritorno-con-un-ospite).

1. Dalla cartella dei sorgenti sulla VPS usare `python3 -B -I prepare_lan.py ../BL2-LAN.ps1` e trasferire sul PC la copia generata nella cartella superiore. Specificare un percorso nuovo. Il modello nel repository contiene il segnaposto `__BL2_HELPER__` e va preparato prima dell'uso. La copia generata include il percorso privato dell'assistente SSH e va conservata fuori dal repository.
2. Sul PC Windows avviare BL2 dal pulsante Gioca di Steam. Attendere l'inizializzazione di SHiFT e restare nel menu. Non passare indirizzi o opzioni al gioco.
3. Quando il server è pronto usare in Windows PowerShell `& .\BL2-LAN.ps1 -Login utente@host`. Lo script richiede un solo processo BL2 già avviato, l'host SSH già verificato e la porta locale di gioco libera. Non servono modifiche al firewall. Annullare eventuali richieste di apertura.
4. Dopo «Canale pronto» selezionare LAN in Opzioni di rete e avviare Trova partite. Lo script ascolta temporaneamente su tutte le interfacce IPv4 alla porta UDP 14001. Accetta solo il primo broadcast locale con porta sorgente attribuita a BL2, chiude l'ascolto e restituisce l'eventuale risposta sul loopback. Il gioco usa un canale separato su `127.0.0.1:7777`. Ctrl+C termina il collegamento.

La modalità LAN usa `BL2LAN01`. Il bit alto dell'intestazione di due byte distingue la ricerca dal gioco. I datagrammi originali transitano invariati verso due sole destinazioni fisse nel loopback del laboratorio. I contatori `to_search` e `from_search` misurano il primo tratto, `to_game` e `from_game` misurano il secondo. Non si ricostruiscono annunci né si salvano pacchetti. La riconsegna del broadcast locale, la risposta del motore e la selezione della partita vanno verificate sul sistema reale. Il tunnel è temporaneo e non misura le prestazioni di una LAN diretta.
