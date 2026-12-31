# The Dust → Sanctuary → The Dust

Prova del 31 dicembre 2026 su server dedicato BL2 per Windows con Proton, senza GPU e senza personaggio locale. Una sola sessione LAN in rete isolata, un solo posto e una copia in memoria dei dati della campagna completata in Cacciatore definitivo a OP0. Il gioco sulla VPS non monta i salvataggi del PC.

**Esito parziale con il giocatore collegato.** Il server ha caricato The Dust, Sanctuary e di nuovo The Dust senza riavviarsi. Il giocatore ha completato l'andata e ha potuto muoversi a Sanctuary con l'arma al livello 51. Al ritorno ha visto The Dust, poi ha perso la connessione durante il caricamento del personaggio. I tre salvataggi del PC erano identici a quelli di inizio prova e il personaggio era al livello 51 al menu. I viaggi restano sperimentali.

## Punto di partenza

Con la sola riconnessione, le due prove precedenti hanno registrato una disconnessione a 60,155 e 60,164 secondi di simulazione a Sanctuary. Nella prova successiva il server ha richiesto una pulizia prima della riapertura. Il giocatore è rimasto a Sanctuary fino all'uscita volontaria, 142,51 secondi dopo il secondo ingresso. Entrambi i controlli del livello 51 e dell'arma sono riusciti. Sul PC è cambiato soltanto `Save0002.sav`.

Il motore ha accettato la richiesta di pulizia a mappa vuota. I registri non indicano quando la pulizia è terminata. Non è stato stabilito un nesso causale tra la pulizia e la scomparsa della disconnessione.

## Regole della doppia tratta

- L'opzione esplicita `--round-trip` abilita la seconda tratta con `--terminal-reconnect --cleanup-before-rejoin`. Rimangono disponibili il profilo ordinario protetto e la prova a viaggio singolo.
- Il laboratorio controlla la continuità del processo di gioco usando il suo identificativo e il suo istante di avvio. Il registro finale conserva solo l'esito del confronto. Verifica anche l'ordine dei mondi nel registro del motore.
- Il server controlla che la destinazione sia vuota, ripristina le missioni e le stazioni e richiede la pulizia prima della riapertura. Il profilo attuale usa una sola richiesta per tratta. La variante con due richieste è descritta fra le prove. Il ritorno è consentito dopo il controllo di stabilità a Sanctuary. Con un ospite serve una nuova selezione al terminale. A server vuoto il ritorno avviene automaticamente.
- Il client PowerShell autorizza al massimo due cambi di porta dello stesso processo BL2. Il ponte mantiene la connessione SSH, sospende l'inoltro durante ogni cambio, scarta i pacchetti in ingresso durante la pausa e richiede traffico bidirezionale prima e dopo ciascuna riapertura.
- Per ogni destinazione con ospite servono una nuova ammissione, il livello 51, arma e inventario caricati, due conferme e almeno altri 75 secondi sia di tempo reale sia di simulazione. Il controllo incrocia il registro dei trasferimenti e i campioni del mondo. La permanenza a Sanctuary fra le tratte deve appartenere alla stessa ammissione.

## Prima prova a vuoto

Un solo processo BL2 ha attraversato `Interlude_P`, `SanctuaryAir_P` e di nuovo `Interlude_P`. Il gioco è rimasto privo di giocatori locali e remoti per tutti i 116 campioni. I sei controlli della sessione LAN hanno verificato un posto libero, il livello di riferimento 50 e la modalità Cacciatore definitivo alla partenza, alla riapertura e alla fine di ciascuna tratta.

| Misura | Sanctuary | The Dust |
|---|---:|---:|
| Riapertura dalla richiesta | 15,52 s | 13,99 s |
| Tempo della mappa al controllo finale | 85,02 s | 81,02 s |
| Missioni completate | 287 | 287 |
| Stazioni registrate | 73 | 73 |

Esito positivo per `same_process`, `route_verified`, `reopened` e `lan_retained`. Il laboratorio si è chiuso con codice 0. I tempi della mappa sono distinti da quelli misurati a partire dalla richiesta.

## Prova dal PC Windows

Con l'andata e il ritorno abilitati, i primi due tentativi si sono fermati all'andata. Il server ha riammesso il giocatore a Sanctuary in entrambi i casi. La tabella riporta i secondi di simulazione dall'inizio della mappa.

| Prova | Nuovo ingresso | Fine di `RestartPlayer` | `Logout` | Intervallo dopo la comparsa |
|---|---:|---:|---:|---:|
| Selezione a intervalli ordinari | 13,976 | 30,672 | 31,119 | 0,447 s |
| Controllo a ogni timer del gioco | 13,491 | 25,540 | 25,998 | 0,458 s |

Sul PC è apparso «Connessione interrotta». Nella seconda prova il giocatore ha visto l'arma e ha potuto muoversi per circa un secondo. In entrambi i casi il processo del server è rimasto attivo. Il ponte ha registrato ancora risposte per circa 40 secondi dopo l'ultimo pacchetto del PC. Non risulta una seconda pausa di viaggio. Il filtro del registro Windows non ha trovato una causa specifica. I tre salvataggi sono risultati identici a quelli di partenza e il personaggio è tornato al menu al livello 51 dopo entrambe le prove.

### Attesa prima dell'avvio rapido

La variante successiva lascia scorrere il conto alla rovescia di BL2 per almeno altri 10 secondi reali e di simulazione dopo che il personaggio è risultato pronto per l'avvio rapido. Il server ricontrolla la selezione a ogni timer di gioco, azzera l'attesa se i requisiti vengono meno e usa il valore di cinque secondi del gioco una sola volta per tratta. Questa modifica riguarda solo i rientri del profilo `--round-trip`. Lo script sul PC e le scadenze di rete sono gli stessi dei due tentativi precedenti.

La prova ha registrato 10,012 secondi reali e 10,013 di simulazione prima dell'avvio rapido. Il giocatore ha confermato il livello 51, l'arma e la possibilità di muoversi a Sanctuary. Il server ha verificato l'equipaggiamento due volte, a 40,031 e 48,171 secondi della mappa. Il personaggio è stato disconnesso a 66,168 secondi, dopo 52,292 secondi dal nuovo ingresso. Il ritorno è rimasto bloccato. Al menu il personaggio era al livello 51. Il solo salvataggio modificato sul PC era `Save0002.sav`.

La richiesta di pulizia era stata inviata a 6,009 secondi. Fra la richiesta e il `Logout` sono passati 60,159 secondi di simulazione, vicini ai 60,155 e 60,164 delle prime due prove senza pulizia anticipata. L'intervallo configurato del motore era 60 secondi. Il contatore interno del tempo trascorso dall'ultima pulizia non era leggibile. Questa corrispondenza temporale suggerisce un controllo sulla pulizia, ma non dimostra che sia stata la causa. Una precedente prova a viaggio singolo con la stessa richiesta aveva superato il primo minuto.

### Seconda richiesta a destinazione vuota

La variante sperimentale ha richiesto al motore due pulizie complete prima di ammettere il giocatore, a distanza di almeno quattro secondi. Il server ha atteso almeno altri due secondi e ha controllato di nuovo accesso, modalità, diario e stazioni. La seconda richiesta è esclusa se compare un giocatore o la mappa perde i requisiti. L'intervallo periodico rimane quello del gioco. Il ponte verifica che siano state emesse entrambe le richieste su ciascuna tratta.

La nuova verifica a vuoto ha completato entrambe le tratte con lo stesso processo BL2, 118 campioni senza giocatori e sei verifiche dell'annuncio LAN. A ogni lettura degli oggetti di rete risultavano un gestore `IpNetDriverSteamworks` e zero connessioni nelle classi monitorate. I conteggi descrivono gli oggetti visibili alla sonda e non indicano se esistano risorse native in attesa di rilascio.

| Misura con due richieste | Sanctuary | The Dust |
|---|---:|---:|
| Prima richiesta, tempo della mappa | 6,000 s | 4,012 s |
| Seconda richiesta, tempo della mappa | 11,009 s | 9,016 s |
| Riapertura dalla partenza | 18,607 s | 17,022 s |
| Controllo finale, tempo della mappa | 84,464 s | 81,515 s |

Il processo è terminato regolarmente dopo la verifica, con `same_process`, `reopened`, `route_verified` e `lan_retained` confermati. Per la prova con ospite è stata avviata una sessione separata con gli stessi controlli.

### Prova con due richieste e personaggio di livello 51

Con l'ospite il server ha richiesto la pulizia a 6,013 e 11,000 secondi di Sanctuary e ha riaperto il traffico 18,760 secondi dopo la partenza. I tre conteggi di rete coincidevano con la prova a vuoto. L'attesa della selezione ha raggiunto 10,004 secondi su entrambi gli orologi. Il personaggio è comparso a 38,689 secondi della mappa e si è disconnesso a 39,090, solo 0,401 secondi dopo. I tre salvataggi erano identici e il livello al menu era 51. Il server non si è arrestato durante il viaggio.

La doppia richiesta non ha impedito la disconnessione. Il codice attivo è tornato a una sola richiesta per tratta. La lettura dei registri accetta anche la variante provata con due richieste e verifica la presenza della seconda quando è prevista.

### Partenza dopo almeno 40 secondi a The Dust

Nell'unico viaggio singolo con uscita volontaria erano passati 38,702 secondi reali dalla comparsa iniziale del personaggio a The Dust alla partenza. Nei quattro tentativi con il ritorno abilitato ne erano passati rispettivamente 18,669, 16,878, 19,906 e 14,824. Il profilo di prova ha quindi atteso almeno 40 secondi reali e di simulazione dalla prima verifica positiva dell'equipaggiamento prima di abilitare la partenza. I rientri hanno mantenuto l'attesa di 10 secondi per la selezione. Il client è rimasto invariato.

Il registro ha misurato un'attesa di 43,919 secondi reali e 43,985 di simulazione prima di abilitare il primo viaggio. Il giocatore ha scelto Sanctuary al terminale. La partenza effettiva è avvenuta 67,890 secondi dopo la comparsa del personaggio. Questo singolo risultato positivo all'andata non dimostra che bastino 40 secondi per evitare le disconnessioni.

| Misura | Andata a Sanctuary | Ritorno a The Dust |
|---|---:|---:|
| Riapertura dalla richiesta | 15,717 s | 14,116 s |
| Nuova ammissione dalla richiesta | 18,279 s | 16,973 s |
| Attesa prima dell'avvio rapido | 10,001 s | 10,007 s |
| Timer del gioco dopo l'attesa | 5 s | 5 s |
| Verifiche del personaggio equipaggiato | 2 | 0 |
| Stabilità dopo la seconda conferma | 77,013 s reali e 77,004 s simulati | Non raggiunta |

Il server ha abilitato la seconda tratta solo dopo la verifica di stabilità a Sanctuary. Il giocatore ha selezionato The Dust nella stessa sessione SSH, senza una nuova ricerca LAN. Il registro del motore conferma la sequenza `Interlude_P → SanctuaryAir_P → Interlude_P` con `same_process`, `reopened` e `reconnect_traffic` veri. I due rientri hanno avuto traffico nelle due direzioni. Sul ritorno mancano le conferme dell'equipaggiamento. Per l'intero percorso `rejoined` e `sustained` sono falsi e il laboratorio ha restituito codice 6. Il server è rimasto attivo fino alla chiusura controllata, senza errori fatali rilevati.

### Punto di interruzione al ritorno

La nuova analisi `admissions` confronta i contatori del server fra gli ingressi. I valori nella tabella sono chiamate osservate durante il singolo ingresso. Il confronto impedisce di attribuire al ritorno i dati già caricati a The Dust all'inizio.

| Evento | The Dust iniziale | Sanctuary | The Dust finale |
|---|---:|---:|---:|
| `ServerUpdatePRIWithSaveGame` | 1 | 1 | 1 |
| `ClientApplySaveGame` | 1 | 1 | 1 |
| `ServerItemSaveGameDataCompleted` | 2 | 2 | 0 |
| `ServerSetSaveGameData` | 1 | 1 | 0 |
| `ApplyPlayerSaveGameData` | 1 | 1 | 0 |
| `ApplyWeaponSaveGameData` | 1 | 1 | 0 |
| `ApplyInventorySaveGameData` | 1 | 1 | 0 |

Al primo ingresso a The Dust, dopo la chiamata `ClientApplySaveGame` il server ha osservato `LoadCachedSaveGame` dopo 2,628 secondi e l'applicazione dell'inventario dopo 3,083 secondi. Al ritorno `Logout` è iniziato dopo appena 1,917 secondi. Il livello replicato era 51, con caricamento e salvataggio entrambi indicati come falsi. Non risulta una nuova chiamata a `RestartPlayer`. La successiva notifica di avvio è avvenuta durante la rimozione dell'ospite con zero giocatori. Il PC ha mostrato la mappa, poi la disconnessione prima dell'arma.

Il confronto svolto sui registri di otto prove distingue le applicazioni complete dai semplici aggiornamenti del livello. Una chiamata osservata sul server non prova la consegna al PC. La causa della chiusura resta da individuare. Il prossimo controllo utile è confrontare la chiusura del canale di replica del salvataggio con l'inizio e la fine della trasmissione degli oggetti durante il secondo rientro, limitando la raccolta a ordine e tempi degli eventi.

## Riproduzione e limiti

Le opzioni complete e la preparazione del client privato sono nella [guida ai viaggi](../VIAGGI.md) e nella [guida LAN](../LABORATORIO.md#client-lan-su-windows). Il comando `python3 -B -m unittest -q` ha superato 424 test. Una prova con datagrammi sintetici su loopback isolato ha verificato due cambi di porta consecutivi nella stessa sessione. Le prove con il gioco richiedono un ambiente già configurato, una copia propria del gioco e un riferimento di campagna compatibile.

La sequenza si ferma dopo il ritorno a The Dust. Non sono stati verificati cicli illimitati, altre destinazioni, diversi giocatori, accesso pubblico o salvataggio dei progressi del mondo. Il laboratorio non ha aperto porte pubbliche né modificato il firewall.
