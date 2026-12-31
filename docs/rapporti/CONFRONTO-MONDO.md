# Il garage di Ellie, Deathtrap e i dialoghi su Interlude

**Il dedicato ha mantenuto la simulazione vicina al tempo reale con un ospite, ma non ha riprodotto il comportamento del mondo della LAN.** Il garage è rimasto chiuso, il personaggio interpellato non ha risposto e Deathtrap è rimasto sul punto di evocazione. In LAN il giocatore ha parlato con Ellie nel garage e Deathtrap ha seguito il giocatore, poi ha attaccato. In quella prova il giocatore ha segnalato forti rallentamenti.

## Come abbiamo fatto il confronto

Un solo client Windows originale ha usato il medesimo personaggio di prova di livello 51. Il PC ha avviato il gioco normalmente da Steam, ha atteso SHiFT ed è entrato dalla ricerca LAN attraverso il canale SSH temporaneo. Per ogni prova sulla VPS abbiamo usato un nuovo prefisso Proton, Steam offline, Cloud disattivato, una rete privata e un'uscita audio virtuale. Il limite complessivo era l'equivalente di due CPU e 4 GiB di RAM. Nessun accesso alla GPU fisica.

* La LAN normale ha caricato una copia temporanea del salvataggio dal menu, con personaggio locale di livello 50 e rendering software.
* Il dedicato ha caricato la stessa mappa senza giocatore locale, usando i dati della campagna estratti dal medesimo riferimento. Il laboratorio ha ripristinato 16 stati di missione con i relativi gruppi e contatori in modalità Cacciatore definitivo. Una missione prevista al livello 51 è rimasta al 50. La ripresa dei progressi di prove precedenti era disattivata.

Il confronto riguarda due percorsi di avvio completi. Cambiano anche la presenza del giocatore locale, il rendering e il metodo di caricamento della campagna. Una sola coppia di prove permette di individuare differenze e formulare ipotesi.

## Il diario e gli eventi della mappa arrivano in ordine inverso

La tabella usa come tempo zero la prima chiamata riuscita a `InitializeWorldMissionState` nel mondo di gioco di ciascuna prova. Sono escluse le chiamate sul menu.

| Evento | LAN normale | Dedicato |
| --- | ---: | ---: |
| Mondo e livello | `Loader` con `Interlude_P` | `Interlude_P` diretto |
| Prima registrazione per Roland | +0,489 s | −10,376 s |
| Prima registrazione per la rampa | +0,507 s | −10,346 s |
| Registrazioni di Roland e della rampa al tempo zero | 0 e 0 | 3 e 15 |
| Voci in `StreamingLevels` a mappa pronta | 8 | 7 |
| `MissionDirectors` e `MissionObservers` all'ultimo campione prima dell’ingresso | 4 e 18 | 3 e 15 |
| Gli stessi due contatori con l'ospite caricato | 4 e 20 | 3 e 20 |

La LAN ha convalidato il diario, è entrata in `PreCommitMapChange` dopo 0,110 s e ha concluso `PostCommitMapChange` dopo 0,742 s. Sul dedicato la prima opportunità di anticipare il caricamento è caduta in `PostBeginPlay` con `bDataValidated=false`. La protezione ha rimandato l'operazione. Al momento del ripristino le 18 registrazioni erano già avvenute.

Le registrazioni sono chiamate cumulative per due missioni. La lunghezza dell'elenco `MissionObservers` misura gli elementi presenti in un istante e può cambiare durante la partita. Anche il numero di livelli in streaming dipende dal percorso di avvio. Il dedicato segnalava caricati e visibili `Interlude_Dynamic`, `Interlude_Audio` e `Interlude_Combat`.

## Garage e missioni

In LAN l'ospite è entrato nel garage e ha parlato con Ellie. Il registro della LAN non contiene un campione delle serrande. Il filtro del primo avvio richiedeva uno stato di avvio 2 o 4, mentre in LAN il gioco è rimasto a 0 anche a personaggio attivo. Per le prossime prove LAN la sonda verifica il controllo del personaggio locale.

Sul dedicato i due campioni, prima e dopo l'ingresso, mostrano entrambe le serrande con collisioni attive, nelle stesse posizioni. Il nodo di animazione collegato alle due porte era fermo a 0. I tre eventi di caricamento osservati per Roland avevano contatore 0. I collegamenti individuati non provano che uno di questi eventi governi direttamente l'apertura. La sonda legge gli oggetti senza azionare la sequenza.

## Dialoghi

Abbiamo verificato l'assenza di `-nosound` nelle due righe di avvio. In entrambe le prove l'uscita virtuale era disponibile e sono stati agganciati gli stessi 40 punti di osservazione. Il PC ha confermato voce e sottotitoli parlando con Ellie in LAN.

I contatori sotto coprono tutto il mondo durante la fase con ospite caricato. `ServerUse` registra interazioni di vario tipo. Per le battute viene contata una sola classe, `WillowGame.WillowDialogAct_Talk`, perché la classe base può ricevere la stessa chiamata. Non è possibile attribuire le 88 chiamate LAN alla sola Ellie. La lettura istantanea `speech` è rimasta a zero anche in LAN, dove il dialogo era udibile.

| Osservazione | LAN normale | Dedicato |
| --- | ---: | ---: |
| Campioni con suono e gestione dei dialoghi abilitati | 83/83 | 51/51 |
| Interazioni `ServerUse` | 15 | 21 |
| Chiamate `TalkStarted` e `TalkFinished` | 88 e 88 | 0 e 0 |
| Campioni dell'uscita virtuale con flusso in riproduzione dopo i primi 100 s di avvio | 33/33 | 0/8 |

Il motore del dedicato ha ricevuto interazioni. I campioni non mostrano un flusso audio locale e le funzioni osservate non hanno avviato battute. Il giocatore ha provato «Parla» con un altro personaggio perché Ellie era irraggiungibile. Il confronto non isola la stessa battuta. Il flusso audio sulla VPS e la riproduzione lato client sono misure distinte.

## IA e Deathtrap

| Campioni con Deathtrap presente | LAN normale | Dedicato |
| --- | ---: | ---: |
| Controller associato al robot | 33/33 | 41/41 |
| Velocità superiore a 1 unità di gioco al secondo | 10/33 | 0/41 |
| Riferimento `Focus` presente | 19/33 | 0/41 |
| Riferimento `Enemy` presente | 0/33 | 0/41 |
| Aggiornamento dello scheletro fuori campo abilitato | 33/33 | 41/41 |
| Rendering rilevato nell’ultimo secondo | 33/33 | 0/41 |

Il dedicato ha registrato due evocazioni. In 39 confronti consecutivi validi all'interno delle due evocazioni la posizione non si è mai spostata di oltre 5 unità. Né il robot né il controller riportavano l'aggiornamento periodico disabilitato. In LAN l'ospite ha visto l'attacco anche se il campo `Enemy` era sempre vuoto al campionamento. Quel campo da solo non identifica l'attacco.

La sonda comune ha visto movimento in 184 delle 876 osservazioni di nemici in LAN e in 0 delle 349 sul dedicato. Si contano più volte gli stessi attori. Una seconda sonda del dedicato non ha trovato nemici entro 2.500 unità dal giocatore nelle 343 misure valide di distanza. Altri personaggi hanno cambiato posizione. Il mancato inseguimento di Deathtrap è riprodotto. Per verificare l'aggressività dei nemici occorre osservare uno scontro a distanza comparabile.

## Fluidità della simulazione

| Intervallo | LAN normale | Dedicato |
| --- | ---: | ---: |
| Tempo reale tra fine di `PostLogin` e inizio di `Logout` | 249,640 s | 166,136 s |
| Tempo di gioco nello stesso intervallo | 220,393 s | 166,423 s |
| Rapporto sull'intero intervallo | 88,28% | 100,17% |
| Rapporto dal primo campione dopo 40 s fino a `Logout` | 91,14% | 99,98% |

Il giocatore ha riferito forti scatti in LAN e gioco fluido sul dedicato. Il rapporto fra `WorldInfo.TimeSeconds` e tempo monotono conferma il rallentamento medio in LAN. I campioni sono distanziati e gli aggiornamenti di gioco avvengono a intervalli discreti. Per questo il rapporto può superare leggermente il 100%. Pause e variazioni di velocità possono influire. I valori non misurano il ping, i fotogrammi al secondo o la stabilità con più ospiti.

Al controllo del gruppo di processi della LAN, il limite CPU era intervenuto in 8.080 su 10.984 periodi dall'avvio. Sul dedicato in 92 su 3.254 periodi. Le finestre comprendono anche gli avvii di durata diversa. Si tratta di periodi in cui il sistema ha limitato l'esecuzione, non di una percentuale di tempo perso. Il picco di memoria rilevato era circa 3,88 GiB in LAN e 3,39 GiB sul dedicato. Nessuna terminazione per memoria esaurita nei controlli.

## Cosa verificare nella prossima prova

1. A server vuoto, riprodurre il passaggio attraverso `Loader` mantenendo zero giocatori locali. Verificare che il motore convalidi il diario prima della prima registrazione di Roland e della rampa. Interrompere il tentativo se la convalida manca. Confrontare contatori e animazione delle porte senza forzarli.
2. Confrontare l'attivazione dei comportamenti di Deathtrap e il legame con il giocatore durante la stessa manovra. Misurare separatamente distanza dal nemico, movimento e azioni. L'assenza del rendering rimane una differenza da isolare.
3. Provare lo stesso personaggio accessibile in entrambe le sessioni e seguire il passaggio dall'interazione alla richiesta di dialogo fino all'avvio della battuta. Verificare voce e sottotitoli dal PC.

Le istruzioni per ripetere il confronto sono nella [guida al confronto su Interlude](../INTERLUDE.md#confronto-tra-lan-normale-e-dedicato). Le sonde per il garage LAN e per distinguere il menu dal mondo sono state affinate dopo la registrazione. L'analisi dei dati raccolti usa la cronologia esplicita per mondo ed esclude il ritorno transitorio allo stato di ingresso durante l'uscita. I risultati riguardano il confronto del 30 dicembre 2026 con un solo ospite.
