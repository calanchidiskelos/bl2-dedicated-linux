# Caricamento del personaggio al ritorno a The Dust

**Stato della prova.** Il dedicato ha caricato entrambe le destinazioni senza riavviarsi. Il viaggio automatico con il giocatore rimane incompleto. L'ultimo ritorno si è interrotto dopo la richiesta di applicazione del salvataggio e prima della conferma degli oggetti. Il recupero manuale è pronto per il collaudo con il PC. Il profilo ordinario mantiene disabilitati i viaggi al terminale.

## Dove si interrompeva il rientro

Nella [prova precedente](ANDATA-RITORNO.md) il server aveva cambiato mappa due volte nello stesso processo. Al terzo ingresso il livello replicato era 51. Il server ha osservato `ClientApplySaveGame`, poi `Logout` dopo 1,917 secondi. Mancavano la conferma di ricezione degli oggetti, l'applicazione del salvataggio, delle armi e dell'inventario e una nuova chiamata a `RestartPlayer`. Sul PC la mappa era comparsa senza arma. Il successivo cambio di stato a zero utenti non costituisce un ingresso riuscito.

## Cosa cambia nella prova

Nella copia temporanea l'opzione `--lan-ip` con `--round-trip` seleziona il driver di riserva `IpDrv.TcpNetDriver` fornito con il gioco. Il laboratorio verifica la classe osservata dal motore a The Dust, a Sanctuary e al ritorno a The Dust prima di ammettere il giocatore. Rimangono invariati i tempi di rete, lo script PowerShell e le attese di preparazione del personaggio. La partenza iniziale richiede almeno 40 secondi dal primo controllo positivo dell'equipaggiamento. Ogni rientro mantiene l'attesa aggiuntiva di almeno 10 secondi prima del conto alla rovescia di 5 secondi.

Il registro separa le prime chiamate di trasferimento per ciascun `PreLogin`, anche se la mappa precedente si è chiusa senza un evento `Logout`. Il confronto usa solo nomi di metodi noti, contatori e tempi. I parametri delle chiamate e il contenuto del salvataggio restano esclusi. La mancata osservazione di una chiamata sul server non stabilisce cosa abbia eseguito il PC.

## Controlli senza giocatore

La sequenza `Interlude_P → SanctuaryAir_P → Interlude_P` è riuscita nello stesso processo BL2, con 116 campioni senza personaggi e sei verifiche positive dell'annuncio LAN. Il motore ha mostrato un solo driver IP e zero driver Steamworks nei cinque rilevamenti. Il controllo finale ha confermato `same_process`, `reopened`, `lan_retained` e `route_verified`. Il laboratorio si è chiuso con codice 0.

| Misura | Sanctuary | The Dust |
|---|---:|---:|
| Riapertura dalla richiesta | 15,531 s | 14,000 s |
| Tempo simulato della mappa al controllo finale | 85,027 s | 81,006 s |
| Missioni completate | 287 | 287 |
| Stazioni registrate | 73 | 73 |

Una verifica separata del ponte con datagrammi sintetici su loopback isolato ha usato tre porte distinte. Dopo il secondo cambio, il destinatario ha visto solo la risposta dalla porta corrente. Il risultato riguarda quella prova e non ricostruisce le porte del precedente tentativo con giocatore.

## Con il giocatore e il driver IP

L'arma e l'inventario sono stati applicati sia a The Dust sia a Sanctuary. Il giocatore ha confermato il livello 51 e il movimento. I tempi della tabella decorrono dall'inizio di ciascuna ammissione.

| Prima chiamata osservata | The Dust iniziale | Sanctuary |
|---|---:|---:|
| Creazione del canale di replica | 1,495 s | 1,855 s |
| `ClientApplySaveGame` | 12,185 s | 21,606 s |
| `ServerItemSaveGameDataCompleted` | 14,962 s | 26,721 s |
| `ApplyWeaponSaveGameData` | 15,210 s | 26,988 s |
| `ApplyInventorySaveGameData` | 15,213 s | 26,990 s |

Il giocatore è stato disconnesso a 66,115 secondi di simulazione a Sanctuary, prima di poter richiedere il ritorno. Il primo evento di uscita osservato è `Destroyed`, seguito da `Logout`. Il ponte SSH era ancora aperto. Il processo del server è rimasto attivo. Il laboratorio ha restituito codice 6 per il percorso incompleto. Sul PC è cambiato soltanto `Save0002.sav` e il livello al menu era 51.

La richiesta di pulizia era stata emessa a 6,003 secondi. L'intervallo fino all'uscita è stato 60,112 secondi, vicino ai 60,159 osservati con il driver originale. La somiglianza non prova che la disconnessione sia causata dalla pulizia periodica. Il passaggio al driver IP da solo non risolve il difetto.

## Preparazione prima di lasciare ogni mappa

La seconda variante usa il driver originale e l'opzione `--cleanup-before-departure` insieme alla pulizia a destinazione già in uso. Il motore riceve una richiesta di pulizia completa anche alla partenza. Il server mantiene aperto il canale mentre aspetta almeno sei secondi reali e di simulazione, con un limite di dodici secondi. Alla fine ricontrolla lo stato del giocatore o l'assenza di giocatori, le missioni, la stazione e la mappa. La fase di preparazione conserva soltanto il numero della tratta e i tempi. La pulizia periodica del motore resta configurata a 60 secondi.

La verifica a vuoto ha completato le due tratte con lo stesso processo BL2, 121 campioni senza giocatori e sei conferme LAN. Il laboratorio ha restituito codice 0 e ha confermato entrambi i controlli prima delle partenze.

| Misura a vuoto | Verso Sanctuary | Verso The Dust |
|---|---:|---:|
| Attesa prima della partenza, tempo reale | 6,800 s | 6,908 s |
| Attesa prima della partenza, simulazione | 6,995 s | 6,995 s |
| Riapertura dalla partenza | 15,801 s | 14,020 s |
| Tempo della mappa al controllo finale | 81,013 s | 82,502 s |

Con il giocatore, il server ha ricontrollato The Dust dopo 6,965 secondi reali e 7,017 di simulazione. A Sanctuary il giocatore ha confermato il livello 51, l'arma e il movimento. Il server ha registrato due conferme dell'equipaggiamento a 38,177 e 44,008 secondi della mappa. La connessione è caduta a 66,183 secondi, cioè 60,151 secondi dopo la richiesta di pulizia a destinazione, con il ponte ancora aperto. Il ritorno non era ancora abilitato. Il processo BL2 è rimasto attivo e il laboratorio ha restituito codice 6. Al menu il livello era 51 e solo `Save0002.sav` era cambiato. Questa variante non ha impedito il distacco.

## Confronto con intervallo di 180 secondi

Per questa prova l'opzione `--travel-purge-window` imposta `TimeBetweenPurgingPendingKillObjects=180` in luogo del valore 60, nella sola copia temporanea di `DefaultEngine.ini`. Il driver rimane quello originale. Viene mantenuta una richiesta di pulizia per destinazione vuota. Non viene richiesta una pulizia prima della partenza. I tempi di rete e il client Windows sono invariati. L'intervallo maggiore può aumentare la memoria utilizzata. L'esperimento conserva il limite di 4 GiB.

Al ritorno serve una permanenza di almeno 190 secondi reali e di simulazione dalla richiesta di pulizia, oltre ai controlli già previsti. Questo riduce il rischio di classificare come successo una disconnessione semplicemente rinviata. Il contatore interno del motore che daterebbe la pulizia effettiva non è disponibile.

La prova a vuoto ha completato il giro nello stesso processo. Il motore ha confermato il valore 180 su entrambe le destinazioni. Sono stati registrati 156 campioni senza giocatori e sei conferme LAN. Il traffico è stato riaperto a 15,432 secondi dalla partenza per Sanctuary e a 14,033 dalla partenza per The Dust. L'ultimo controllo è avvenuto 190,266 secondi reali e 190,544 secondi simulati dopo la richiesta finale. Il laboratorio ha restituito codice 0.

## Con il giocatore e l'intervallo di 180 secondi

A Sanctuary il motore ha confermato il valore 180. La richiesta di pulizia era stata emessa a 6,010 secondi di simulazione. Dopo una selezione idonea per 10,998 secondi reali il server ha richiesto il conto alla rovescia di 5 secondi. Il gioco ha chiamato `RestartPlayer` a 38,663 secondi e `Logout` a 39,120, solo 0,457 secondi dopo. La partenza della seconda tratta è rimasta bloccata.

Il PC era ancora in caricamento. Il server ha osservato `ClientApplySaveGame`, poi l'uscita dopo 3,125 secondi, senza completamento degli oggetti. Al momento dell'uscita il campo `bSaveGameLoaded` era già vero. Il livello replicato e quel campo da soli erano quindi insufficienti per riconoscere un personaggio giocabile. I tre salvataggi del PC erano identici e il livello al menu era 51. La disconnessione è avvenuta 33,110 secondi dopo la richiesta di pulizia. Portare l'intervallo a 180 secondi non ha evitato questo errore.

## Conto alla rovescia originale

Con `--native-rejoin` il server lascia terminare il timer di BL2 dopo entrambi i cambi mappa. La prima selezione a The Dust mantiene l'avvio rapido. Il limite di osservazione fino alle due conferme passa da 130 a 185 secondi dalla partenza. Restano invariati i timeout di rete. Il laboratorio può restare attivo fino a 925 secondi, con un limite esterno di 990 secondi.

La prima selezione valida di ciascun rientro ha mostrato un timer residuo di 115 secondi. Non è stato registrato alcun `quick_start` durante i due rientri. La tabella riporta i secondi trascorsi dal rispettivo `PreLogin`.

| Passaggio osservato dal server | The Dust iniziale | Sanctuary | The Dust finale |
|---|---:|---:|---:|
| Creazione canale di replica | 1,507 | 2,332 | 1,696 |
| `ClientApplySaveGame` | 11,854 | 122,216 | 121,698 |
| `ServerItemSaveGameDataCompleted` | 14,631 | 125,098 | Assente |
| `ApplyWeaponSaveGameData` | 14,839 | 125,321 | Assente |
| `ApplyInventorySaveGameData` | 14,843 | 125,323 | Assente |

A Sanctuary il giocatore ha confermato arma, livello 51 e movimento. La verifica di stabilità è riuscita a 221,043 secondi della mappa. Tornato a The Dust il giocatore ha visto lo scenario senza interfaccia né arma. Tra `ClientApplySaveGame` e l'uscita sono trascorsi 1,036 secondi. Anche questa volta sono mancate la seconda richiesta dei dati delle missioni, la ricezione degli oggetti e la creazione del personaggio. L'ordine osservato non permette di attribuire l'errore alla richiesta delle missioni. Il server ha rilevato un solo processo BL2, entrambe le riaperture, nessun errore fatale e nessun dump. Il laboratorio ha restituito codice 6. I tre salvataggi del PC erano identici e il livello al menu era 51.

Il ponte Windows si è chiuso con 10054 dopo 490 secondi. I 20.619 pacchetti di gioco inviati dal PC corrispondono ai 20.460 inoltrati dalla VPS al gioco più 84 e 75 trattenuti e scartati nelle due pause previste. I 12.435 pacchetti di risposta coincidono ai due estremi. Questo riscontro riguarda il ponte. Non garantisce l'elaborazione dei pacchetti nel gioco e non identifica chi abbia avviato la disconnessione.

## Recupero con una nuova ricerca LAN

Il profilo sperimentale `--recover-dust` richiede `--native-rejoin` e una prova privata con un solo ospite. Il terminale resta bloccato dopo il secondo viaggio. Se il terzo ingresso si interrompe prima della ricezione degli oggetti, il server attende l'uscita del giocatore e due controlli della mappa vuota, della campagna e della disponibilità del posto. Se il primo canale è chiuso e tutte le verifiche riescono, è ammessa una sola nuova ricerca LAN. La procedura non ricarica la mappa, non riavvia BL2 e non trasferisce dati di un personaggio precedente. Il laboratorio ha un limite di 1.290 secondi, più il margine per la chiusura. È previsto un solo canale attivo per volta.

I controlli su `transfer_complete` distinguono per ogni ingresso i due metodi di ricezione e le tre applicazioni di personaggio, armi e inventario. Il risultato automatico `sustained` rimane separato dall'eventuale `recovered_dust`. Il test di trasporto su loopback isolato ha verificato sei porte di origine distinte e lo scarto dei pacchetti di gioco anticipati prima della nuova risposta LAN.

Il controllo in memoria ha riutilizzato gli eventi, gli orari e i contatori dei due ritorni falliti. Con gli oggetti della mappa vuota e la disponibilità della LAN simulati, entrambi i casi hanno raggiunto il consenso a un solo nuovo ingresso. Il test di avvio in isolamento ha raggiunto The Dust con 287 missioni e 73 stazioni. La finestra è stata chiusa prima dell'ingresso del PC. Il laboratorio ha restituito codice 6 per il percorso incompleto e Steam è uscito con codice 0.

### Cosa resta da verificare sul PC

1. Usare il personaggio di prova di livello 51 con backup. Al primo ingresso usare lo script di andata e ritorno con `-Reconnect -RoundTrip`. Aspettare l'abilitazione del terminale su ciascuna mappa.
2. Se il ritorno automatico fallisce prima di ricevere gli oggetti, attendere il menu, il controllo dei tre salvataggi e la chiusura del canale. Il server concede fino a 80 secondi per la pulizia ordinaria della mappa. La conferma richiede due controlli distanti almeno due secondi, l'annuncio LAN attivo e il posto libero.
3. Solo dopo `recovery_ready` e la disponibilità del secondo canale, avviare lo stesso script senza le opzioni di viaggio. Eseguire una sola ricerca LAN e rientrare a The Dust. Annullare eventuali salti di missione o sovrascritture. Non selezionare un'altra destinazione.
4. Verificare che il personaggio si muova al livello 51, con arma, scudo e inventario. Il laboratorio attende fino a 220 secondi dal consenso al recupero per ottenere due conferme, poi almeno 76 secondi di stabilità. Confrontare i salvataggi dopo l'uscita.

La prova sarà positiva solo con il nuovo trasferimento completo e il giocatore stabile nello stesso processo. Il server non salva né riutilizza l'inventario dell'ospite per ricostruire il personaggio.
