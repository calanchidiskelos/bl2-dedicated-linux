# Spark e lobby private sul dedicato Windows

**Obiettivo in sviluppo** — Consentire a tutti di entrare online senza usare la LAN. L’unica mappa del server è Caustic Caverns. Le altre mappe citate documentano prove precedenti.

**Stato del collaudo del 1° gennaio 2027** — Un ospite è entrato in LAN. Su Caustic Caverns il dedicato registra per breve tempo un utente locale senza personaggio. La registrazione si perde prima dell’autenticazione SHiFT. Restano da verificare la pubblicazione su SHiFT, l’ingresso di un ospite online e la visibilità degli spari dal suo PC.

## Cosa ha mostrato il confronto

| Caso | Osservazione |
|---|---|
| Menu originale, un giocatore locale | Creando direttamente una lobby con «Solo invito online» lo stato delle impostazioni di `Game` è passato da 0 a 1 entro 3,2 s. `CurrentGameState` è rimasto a 0. La voce associata e il nome della sessione corrispondevano. |
| Dedicato, configurazione SHiFT e nessuna richiesta Spark esplicita | Stati 0/0 in 41 letture per oltre 147 s. |
| Dedicato, richiesta di creazione dopo l’attivazione locale di Spark | `CreateOnlineGame` ha restituito vero. Stati 0/0 in 40 letture per oltre 141 s. Quattro controlli di risoluzione della destinazione negativi. Questa condizione di creazione è stata rimossa. |
| Dedicato, inizializzazione a The Dust | Login indicato come `LS_LoggedIn`. Dopo 120 s `IsInitializing()` era vero e `IsInitialized()` e `IsTmsComplete()` erano falsi. Nessuna notifica finale osservata. |
| Dedicato, inizializzazione anticipata in `MenuMap` | Stato ancora incompleto, prima e dopo il viaggio. `CurrentStep = 0`, `Waiting = False` e `IsDisabled() = False`. La sonda ha osservato un ritorno 0 dal metodo booleano `StartProcess` durante la chiamata iniziale. |

Il menu usa quattro posti logici pubblici anche con la spunta «Solo invito online». Il dedicato continua a usare un posto privato, zero pubblici, annuncio disattivato e nessun ingresso tramite presenza. Cambiano anche la mappa, il tipo di host e il numero di giocatori locali. Il confronto non dimostra quale differenza impedisca il completamento. Il dato TMS è un indicatore da confrontare con il client originale. I metodi nativi possono passare fuori dagli hook dello SDK.

La prova ha conservato una sola chiamata a `RefreshDLC(True, False)` in MenuMap e l’attesa di almeno sei secondi dopo l’enumerazione. A The Dust le letture erano 36 contenuti installati, 0 rifiutati, 21 pacchetti e 21 gruppi di compatibilità con nome. `HasCompatibilityData()` era vero e `NeedsCompatibilityPack()` falso.

## Confrontare il primo passaggio di Spark

Il menu e il dedicato usano lo stesso osservatore PRE e POST per sette funzioni. L’osservatore registra la firma, il tempo relativo e la corrispondenza con l’oggetto attivo. Distingue un ritorno booleano falso, un byte di valore zero e un valore assente. Registra le prime otto chiamate per metodo e fase e poi le successive potenze di due fino a 1024.

Nel confronto a parità di profilo e configurazione del menu il metodo `InitWithController` aveva `bNewPrimary=True` in entrambi i casi. Gli osservatori hanno verificato l’oggetto attivo e la firma senza argomenti con ritorno booleano. Il menu aveva un controller locale con tre destinatari di notifica. Il dedicato era vuoto.

| Misura | Menu originale | Dedicato in MenuMap |
|---|---|---|
| Ritorno di `StartProcess` | `True` | `False` |
| `Waiting` subito dopo il ritorno | Vero | Falso |
| Passaggi osservati con `PerformStep` | Da 0 a 5 in circa 5 s | Nessuno |
| Inizializzazione Spark | Completata, due notifiche osservate | Incompleta dopo 120 s |

Il primo rifiuto osservato precede il viaggio. Il confronto opzionale `--spark-menu --attended` omette il solo parametro `-unattended` dall’avvio dedicato. Anche in quella prova il ritorno è stato falso. Nel primo avvio grafico della serie Spark è arrivato al passo 5 anche se la sessione veniva poi distrutta senza passare allo stato 1.

Per analizzare la cronologia usare `python experiments/windows/lobby_compare.py percorso/al/registro.jsonl` sul registro del menu o sul registro privato del server. Confrontare `spark_timing.registered` e `spark_timing.events`. Il tempo parte dalla prima chiamata rilevata in ciascun processo. I valori di `menu_periods` riguardano il solo menu. Una misura assente non equivale a un ritorno negativo.

## Confronto TMS

Nel secondo avvio grafico, il gioco ha chiesto il nome del file di aggiornamento e ha segnalato il completamento TMS circa 36 ms prima di `InitWithController`. Il processo ha eseguito sei passaggi in circa 4,4 s e le impostazioni di `Game` hanno raggiunto lo stato 1. La sonda non ha visto chiamate a `ReadTitleFile` nel menu. Non è possibile dedurre quale componente abbia letto i dati o se fossero già presenti nella cache.

La modalità sperimentale `--spark-only --title-read` controlla il servizio Steamworks a The Dust. Usa solo il nome restituito dal gioco, dopo averne controllato il formato, e richiede al massimo una lettura. Non applica file e non chiama `SetTmsComplete`. Il server procede con Spark solo in caso di conferma nativa di TMS. La sonda confronta i nomi in memoria e registra soltanto l’esito della corrispondenza.

Nella prova dedicata il servizio ha restituito `OERS_Failed`. Sia il parametro booleano della notifica `OnReadFileComplete` sia il risultato di `ReadTitleFile` erano falsi. La prova si è arrestata prima di una richiesta Spark. Questo risultato riguarda il percorso Steamworks esaminato. Non dimostra che la mancata lettura sia la causa del rifiuto di `StartProcess`.

## Origine della notifica TMS

Il menu passa da `STARTUP_DlcEnumeration` a `STARTUP_PatcherDownload`. La classe
`WillowGame.WillowGFxMoviePressStart` espone sia la richiesta
`DownloadPatcherFiles` sia la notifica di fine lavoro
`PatcherDownloadProcessComplete`. Il gioco segnala il completamento TMS
sull'interfaccia Spark **prima** che il menu riceva la notifica di fine lavoro.
Quest'ultima fa avanzare il menu verso l'autenticazione e la creazione della sessione.
Chiamarla a mano non riproduce il caricamento.

La sonda `sp_press_trace` abbina ingresso e uscita incondizionata di 37 metodi.
Il riepilogo `spark_startup` di `lobby_compare.py` elenca le funzioni osservate
ancora attive in `outer`. Una lista vuota lascia aperta la possibilità di una
chiamata asincrona o di un passaggio interno non esposto allo SDK. Un record
`gap` invalida la ricostruzione locale. Il tracciamento non salva identificatori
dei thread, file scaricati, nomi dei file o parametri di rete.

Nella sola VM di laboratorio, con Steam online e senza personaggi, l'opzione
`--startup-files` è disponibile con `--spark-menu` dopo i controlli DLC in
MenuMap oppure con `--spark-only` dopo l'arrivo a The Dust. Esclude la lettura
diretta `--title-read`, la creazione di sessioni e gli inviti. La prova verifica
le firme sul tipo originale, richiede che nessuna schermata iniziale sia attiva
e costruisce un solo oggetto temporaneo. Non apre la schermata. Due osservatori
PRE impediscono solo a questo oggetto di proseguire nella navigazione del menu o
creare una sessione. Il gioco conserva la gestione dei contenuti e delle licenze.

La sonda richiede una volta `DownloadPatcherFiles()`. Per richiedere poi Spark
deve osservare la notifica TMS sul servizio attivo, la conclusione del download
sull'oggetto temporaneo e due letture positive consecutive di `IsTmsComplete()`.
Se la schermata termina il lavoro senza notifica TMS, la prova si arresta.
Il limite alla successiva verifica è di 15 secondi. Nessun ritorno viene sostituito. Il viaggio verso
The Dust può riuscire anche se la prova TMS fallisce. In modalità MenuMap
l'attesa è compresa fra il controllo DLC e la singola registrazione di
`travel_ready`. Il server LAN ordinario non usa queste opzioni.

### Gestione della risposta nel controller

Il terzo confronto del menu ha registrato tutte e 37 le coppie senza lacune.
Il menu registra `AddDownloadPatcherFilesCompleteDelegate` sul controller e
chiama `WillowPlayerController.DownloadPatcherFiles`. Dopo aver ottenuto il
nome del file, il controller chiama `SparkInterfaceImpl.IssueSparkRequest`.
Circa 315 ms dopo, `WillowPlayerController.HandleDownloadPatcherFileResponse`
riceve la risposta. Durante questa funzione il controller esegue
`DownloadPatcherFilesComplete`, all'interno della quale si osservano nell'ordine
`SparkInterfaceImpl.SetTmsComplete` e la notifica alla schermata del titolo.
Nel seguito del menu `StartProcess` restituisce vero e Spark completa il passo 5.

Nella VM isolata dai dati personali, `--spark-menu --controller-files` avvia
una prova separata con un solo controller temporaneo, privo di Player e Pawn.
L'opzione aggiuntiva `--menu-listener` attende almeno quattro secondi e
registra il destinatario originale su un oggetto del menu mai aperto. Il
percorso è limitato alla sola MenuMap. Il controller può ottenere una voce
nel registro delle identità del motore. In una prima prova il passaggio a
Loader lo ha contato come giocatore anche senza alcun accesso. Per questo la
versione attuale impedisce il viaggio in tutte le prove con controller e chiude
il processo all'esito della misura, anche se TMS dovesse riuscire. Il limite
del supervisore per questo esperimento è di 120 secondi. Nessun avvio di
sessione, invito o tentativo di autenticazione con il controller di prova.

Prima e dopo il viaggio ordinario, in assenza del controller e della schermata
iniziale, sono presenti IniLocPatcher e SparkInterfaceSteamworks. Con una
schermata temporanea il gioco restituisce subito il controllo senza chiedere
il nome del file. Usare il motore come proprietario dell'oggetto ha consentito
di completare la prova dopo la chiusura anomala osservata con un proprietario
nullo. Una lunga attesa in MenuMap ha anche visto il gestore DLC ritirare il
consenso alla compatibilità. La prova ora termina al primo ritorno del menu
privo di notifica, mantenendo tutti i controlli del gestore.

Il controller privo di giocatore ottiene il nome del file. Nella prova
immediata, in quella con 9,908 secondi di attesa e in quella senza
`-unattended` con 14,879 secondi di attesa il menu riceve la notifica
di fine lavoro, ma non si osservano la richiesta a Spark, la gestione della
risposta o il completamento TMS. La condizione interna che esclude la richiesta
rimane da determinare. Il laboratorio non crea manualmente richieste o risposte
di rete e non imposta TMS.

## Uso in laboratorio

Le prove richiedono la [preparazione della VM Windows](README.md) e una copia di laboratorio già verificata. I percorsi di esempio dei file di input, l’utente di test e la topologia di rete sono vincoli della VM usata per lo sviluppo. I due MAC assegnati e le reti private in `run_private.py` sono parametri del laboratorio. Il programma si ferma in un ambiente diverso. Lo script non configura Hyper-V, le regole del firewall o il NAT. L’operatore controlla separatamente che non esistano inoltri pubblici.

* `lobby_client.py` e `lobby_probe.py` osservano il menu originale in una copia separata. Il menu può aprire automaticamente una lobby per amici prima della scelta della modalità. Per analizzare un registro locale del menu usare `python experiments/windows/lobby_compare.py percorso/al/registro.jsonl`.
* `run_private.py` richiede `--control-dir` con una nuova cartella di controllo del laboratorio. In assenza di una modalità attiva osserva il dedicato. `--inspect-offline` raccoglie le dichiarazioni dei metodi nella VM isolata.
* `--spark-only` tenta una sola inizializzazione a mondo pronto. `--spark-menu` anticipa la richiesta in MenuMap dopo il controllo dei DLC. Entrambe escludono la creazione di sessioni e l’invio di inviti.
* `--spark-private` può richiedere la creazione solo dopo due letture positive consecutive e un ulteriore controllo. Richiede login, Spark attivo, processo abilitato, inizializzazione e TMS completati, server vuoto e controlli della campagna superati. Rifiuta le opzioni di invito e avvio. Il vecchio `--create-private` è una modalità di confronto separata che non verifica Spark.
* `spark_path.py` verifica la firma esposta dal gioco e usa l’indice 0 solo dopo il login nativo. I tre parametri di notifica del chiamante restano scollegati. Il codice non crea giocatori locali, non invia notifiche di successo e non modifica compatibilità o diritti sui DLC.

Le prove richiedono Steam Cloud di BL2 disattivato e nessuno slot personaggio nella VM. I controlli dell’indice e del profilo online richiedono impronte locali verificate separatamente per riusare i dati di prova. Tenere privati impronte, registri grezzi, contenuti della cartella di controllo e file di gioco. Le modalità di prova sono limitate a 15 minuti per processo, con arresto tramite il file `STOP` nella cartella di controllo.

## Login del controller durante il download TMS

Il confronto usa lo stesso client Steam online nella VM. La sonda legge gli esiti
di funzioni native solo durante `WillowPlayerController.DownloadPatcherFiles`.
Rimuove gli osservatori temporanei all’uscita e limita le letture a 32.
Conserva i nomi dei metodi e gli esiti booleani, senza parametri di rete.

| Misura | Menu originale | Dedicato in MenuMap |
|---|---|---|
| Giocatori locali | 1 | 0 |
| Controller associato a un Player | sì | no |
| Pawn | assente | assente |
| Stesso OnlineSub del mondo | sì | sì |
| Nome del file di aggiornamento disponibile | sì | sì |
| GetLoginStatus del sottosistema durante la chiamata | connesso | chiamata non osservata |
| GetLoginStatus del controller | connesso | non connesso |
| IssueSparkRequest per il file | sì | assente |
| TMS completato | sì | no |

Nel menu la richiesta è iniziata a 333,345 s e la risposta è arrivata a
333,701 s. A 338,340 s Spark era inizializzato al passo 5. Nel dedicato
il controller temporaneo aveva una voce nella lista di replica ma nessun
Player. Il controller ha terminato il download senza inoltrare la richiesta.
Il supervisore lo ha arrestato in MenuMap. Il conteggio per il timeout di
risposta parte ora dalla chiamata effettiva, separatamente dalla preparazione.

Il risultato individua una differenza di login dentro il gioco. Un accesso
Steam valido per il processo non assicura il login del controller. Resta da
individuare un percorso nativo supportato senza utente locale. Il test non
modifica gli esiti della verifica e non imposta lo stato TMS.

## Verifica del login dedicato a Caustic Caverns

Nel collaudo del 1° gennaio 2027, la VM ha caricato `Caverns_P` con limite 4,
nessun giocatore locale, nessun ospite e nessuna identità in replica. I controlli
della campagna e dei DLC sono riusciti. L'account Steam del processo risultava
connesso. La prova non ha aperto una partita pubblica.

| Controllo nativo | Risultato osservato |
|---|---|
| `OnlineSubsystemSteamworks.AutoLogin()` | 3 chiamate automatiche, 3 ritorni falsi |
| `Engine.GameInfo.ProcessServerLogin()` | 3 chiamate automatiche, 3 ritorni falsi |
| `WillowGameInfo.RegisterServer()` | 3 ritorni senza valore, nessuna conferma di pubblicazione |
| `IsGearboxAccountSignedIn(0)` | falso |
| `IsGearboxAccountAuthenticated(0)` | falso |
| `IsTmsComplete()` | falso |

Un ritorno falso da `ProcessServerLogin` non equivale al rifiuto di credenziali
da parte di SHiFT. La [documentazione di GameInfo per UE3](https://wiki.beyondunreal.com/UE3%3AGameInfo_instance_functions_%28UDK%29#ProcessServerLogin)
descrive un tentativo asincrono condizionato ai parametri di avvio. Il laboratorio
non passa credenziali sulla riga di comando. Lo stato Steam dell'applicazione,
il login del controller e lo stato dell'account Gearbox sono verifiche distinte.
I valori dell'account sono stati letti prima dell'inizializzazione Spark.
Non provano che un account sia scollegato o che la password sia errata.

### Riproduzione

* Nella VM isolata, `--inspect-offline --caverns-preflight` elenca le
  dichiarazioni dei servizi in MenuMap e a destinazione. Il filtro ha restituito
  166 firme per fase, con gli stessi nomi e senza raggiungere il limite di 384.
  Raccoglie i tipi dei parametri e i nomi delle classi. Nessuna chiamata di login
  viene aggiunta. L'elenco filtrato non copre le funzioni native non esposte.
* Nella VM di prova con Steam online e le verifiche di profilo già eseguite,
  `--spark-only --caverns-preflight --server-login` osserva le chiamate naturali
  con hook POST. Solo se non è stato osservato alcun tentativo può chiedere
  una volta al gioco di eseguire il proprio `ProcessServerLogin()` senza argomenti.
  Nel collaudo il gioco aveva già tentato il login. La sonda non lo ha ripetuto.
* I registri locali `server_event`, `server_login`, `server_account` e
  `server_finish` distinguono gli esiti delle chiamate e lo stato di TMS.
  `no_native_tms` termina il tentativo prima della richiesta Spark. Anche
  con `native_tms` il profilo resta di sola verifica e non pubblica sessioni.

Il login separato dei [server Steamworks](https://partner.steamgames.com/doc/sdk/api)
non documenta un ingresso dedicato in SHiFT. Per l'implementazione standard
di [UE3, sezione Lobbies](https://docs.unrealengine.com/udk/Three/OnlineSubsystemSteamworks.html)
il browser dei server e la lobby Steam sono percorsi distinti. Resta da
verificare con Gearbox se questa versione di BL2 esponga un ingresso SHiFT
senza controller locale. Non si può dedurre un limite definitivo del gioco
dalla sola documentazione del motore.

## Utente locale nel processo dedicato

L’obiettivo è usare l’account Steam dello slot zero per SHiFT senza un client
grafico e senza riservare un posto all’host. Il profilo `caverns4` sceglie
`Caverns_P` prima dell’avvio. Il caricamento tecnico passa da MenuMap e Loader.
Nessun personaggio deve raggiungere la mappa attraverso la campagna.

La sonda ha trovato 197 dichiarazioni di funzioni nel dedicato
sia prima della partenza sia a destinazione. In entrambe le fasi il motore
conosce la classe del giocatore locale. All’inizio non risultano istanze di
`LocalPlayer`, controller o viewport. Questo è coerente con il
[modello di rete di UE3](https://docs.unrealengine.com/udk/Three/NetworkingOverview.html).
La [firma di CreatePlayer in UE3](https://greatemerald.eu/uncodex/UT3/engine/gameviewportclient.html)
è servita come riferimento. Il laboratorio controlla la firma effettiva di BL2.

La sonda costruisce un solo oggetto `WillowGameViewportClient` in memoria.
Il percorso ordinario chiama una volta `CreatePlayer` con `bSpawnActor=False`.
Lascia invariati gli stati di accesso e le decisioni del servizio. Soltanto
il gioco gestisce l’elenco `GamePlayers`. Il programma richiede tre controlli
positivi intervallati nel tempo, processo dedicato, zero personaggi e zero
sessioni. Il ramo di prova non ha accesso alla creazione di partite.

| Prova nella VM | Evidenza |
|---|---|
| VM isolata a Caustic Caverns | A 0,025 s dalla chiamata c’era un utente registrato. A 2,887 s l’oggetto esisteva ancora ma era scollegato. Sono gli istanti delle due letture. Il momento esatto della rimozione è sconosciuto. La sonda ha registrato `user_detached`. |
| Steam online a Caustic Caverns | Il login di piattaforma è valido. Al ritorno della chiamata si trova un utente locale, senza attore né controller, con `NetMode=1`, zero giocatori e zero identità replicate. Al controllo successivo la registrazione è persa. |
| Steam online in MenuMap | Stesso esito prima di qualsiasi viaggio. L’oggetto esiste ancora, ma non figura in `GamePlayers` e ha perso il riferimento al viewport. Nessuna chiamata osservata dai due hook di rimozione. Il componente che lo ha scollegato rimane da identificare. |
| Controller completo in MenuMap | In una versione sperimentale scartata il login del motore ha prodotto un’identità replicata ed è seguito un arresto anomalo del processo. Questa variante è esclusa dal codice pubblicato. |

Il problema si riproduce anche a rete isolata. La sonda ferma il processo
di prova alla perdita dell’utente. Non c’è un verdetto
di rifiuto di SHiFT. La richiesta Spark di questo percorso richiede che
la registrazione sia ancora valida. Il limite di quattro giocatori nel
mondo vuoto non dimostra l’esistenza di quattro posti pubblici su SHiFT.

### Quando si perde la registrazione

Il primo registro ordinario poteva saltare 2,5 secondi tra due campioni.
La sonda ora osserva separatamente le notifiche del motore e i primi
aggiornamenti. Si limita a registrare tempi, nomi di metodi predefiniti,
conteggi e confronti fra oggetti. La notifica di rimozione non viene bloccata.

Nel test di riferimento a Caustic Caverns, `NotifyPlayerAdded` termina a
21,625 ms dall’inizio della misura. `CreatePlayer` ritorna a 22,299 ms e
la sonda completa le verifiche iniziali a 51,310 ms. Il motore invoca
`NotifyPlayerRemoved` a 54,890 ms senza che il tempo del mondo sia avanzato.
Alla fine della notifica l’utente è ancora presente. Alla prima lettura del
timer, a 432,361 ms, l’elenco è già vuoto e il collegamento al viewport è perso.
Questi tempi includono il costo degli osservatori. Non misurano il momento
esatto della cancellazione. Il segnale precede il controllo successivo di
sessione e login della sonda.

I confronti seguenti usano una VM senza rete e processi separati. Aggiungere
le opzioni indicate a `--inspect-offline --caverns-preflight --local-user`.

| Opzione aggiuntiva | Risultato |
|---|---|
| `--retain-local` | L’SDK conferma `KEEP_ALIVE` sui due nuovi oggetti. Entrambi esistono ancora al secondo controllo. L’elenco degli utenti è vuoto. |
| `--bind-view` | La sonda collega il componente al motore solo se non esiste già un viewport e disattiva il rendering. Il motore rimuove sia il collegamento sia l’utente. |
| `--local-menu --pair-local` | Solo in MenuMap, senza viaggio. Un controller creato separatamente resta associato all’utente, senza Pawn. La registrazione si perde. Resta una voce di replica del controller, quindi questa modalità non è idonea per una partita. |
| `--local-menu --pair-local --bind-view` | Il controller resta collegato e senza personaggio, ma l’utente perde la registrazione e il motore scollega il componente. |
| `--initial-local` | [CreateInitialPlayer](https://www.bad-day.se/uncodex/udk2011-03beta2/Source_engine/gameviewportclient.html) sceglie lo slot primario e restituisce vero, senza errore. La sonda osserva una sola richiesta con `bSpawnActor=False`. Segue comunque la rimozione. |

Tutti e sei i test hanno mantenuto `NetMode=1`, limite 4, nessun giocatore
in partita e nessuna sessione online. I tempi sono espressi in millisecondi
dall’avvio della singola osservazione. L’ultima colonna indica le identità
replicate al controllo finale. Il tempo del mondo non era ancora avanzato
all’inizio di ciascuna notifica di rimozione.

| Prova | Ritorno dalla creazione | Inizio notifica di rimozione | Prima lettura successiva con elenco vuoto | Identità |
|---|---:|---:|---:|---:|
| Riferimento | 22,299 | 54,890 | 432,361 | 0 |
| Protezione dalla raccolta degli oggetti | 6,748 | 38,937 | 843,387 | 0 |
| Controller senza personaggio | 6,891 | 101,034 | 973,841 | 1 |
| Componente senza rendering collegato | 7,200 | 51,233 | 354,470 | 0 |
| Controller e componente collegato | 23,275 | 119,196 | 849,711 | 1 |
| Scelta automatica dell’utente | 8,944 | 52,105 | 920,902 | 0 |

La prova con il solo controller è stata fermata dal supervisore su richiesta
dopo il distacco. I frequenti eventi `PlayerTick` occupavano le finestre di
campionamento condivise con `Timer`. La verifica in MenuMap ora usa entrambi
gli eventi. Nella prova combinata il controllo ha rilevato autonomamente la
perdita della registrazione e ha chiuso il processo.

Il [codice di riferimento UE3](https://greatemerald.eu/uncodex/UT3/Source_engine/gameviewportclient.html)
distingue l’oggetto `GameViewportClient` dalla superficie nativa `FViewport`.
La prova collega il primo e non apre finestre. L’assenza di una superficie
nativa è un’ipotesi da approfondire. La notifica osservata non identifica la
funzione nativa responsabile della rimozione. Il laboratorio non reinserisce
gli utenti e non cambia gli esiti delle verifiche.

### Chiusura del viewport sul dedicato

Il motore scollega il componente anche con l’elenco utenti vuoto.
Il confronto ha usato cinque processi dedicati distinti nella VM isolata,
con Steam offline e senza client grafico. In MenuMap il supervisore ha
impedito il viaggio. A Caustic Caverns la prova inizia dopo il caricamento
della mappa.

Per ripetere una riga, aggiungere le opzioni indicate a
`--inspect-offline --caverns-preflight --local-user --bind-view`.
Con `--view-only` la sonda collega il componente senza chiamare
`CreatePlayer` e osserva fino al distacco o al primo campione dopo dieci secondi.
Le cifre indicano millisecondi dall’avvio della singola osservazione, incluso il costo della sonda.
L’ultima colonna è la prima lettura senza collegamento, quindi indica
un limite superiore per l’istante del distacco.

| Mappa | Opzioni aggiuntive | Collegato | ViewportClosed | NotifyPlayerRemoved | Scollegato |
|---|---|---:|---:|---:|---:|
| MenuMap | `--local-menu --view-only` | 3,033 | — | — | 881,346 |
| MenuMap | `--local-menu` | 3,139 | 44,681 | 45,497 | 919,980 |
| Caverns_P | `--view-only` | 3,064 | — | — | 781,229 |
| Caverns_P | nessuna | 3,341 | 53,902 | 54,666 | 255,709 |
| Caverns_P | `--initial-local` | 4,022 | 77,287 | 78,130 | 245,456 |

Quando è presente l’utente, il primo evento di chiusura osservato è
`Engine.LocalPlayer:ViewportClosed` sullo stesso oggetto restituito dal gioco.
Durante la chiamata arriva `Engine.GameViewportClient:NotifyPlayerRemoved`
sul componente di prova. All’uscita da `ViewportClosed` esiste ancora
un utente in `GamePlayers` e il componente è ancora collegato. Al primo
timer successivo entrambi i riferimenti sono assenti. L’oggetto utente
esiste ancora, senza controller, personaggio o identità replicata.
Le notifiche sono state osservate senza modificarne l’esito.

In tutte le prove `Engine.Client` era vuoto e il conteggio delle istanze
di `Engine.Client` escluse quelle predefinite era zero. Nessuna chiamata
naturale a `Init`, `PostRender` o `GetViewportSize` è apparsa nella finestra
osservata. Le dichiarazioni di `Viewport` e `ViewportFrame` indicano due
strutture `Pointer`. La sonda le registra come sconosciute e non ne legge
il contenuto. Fra le otto funzioni pertinenti rilevate nelle classi
esaminate manca una funzione esplicita per creare una superficie senza
finestra. Nel [riferimento UDK](https://www.bad-day.se/uncodex/udk2011-03beta2/Source_engine/gameviewportclient.html)
`Init` configura console e interfaccia e chiama `CreateInitialPlayer`.
La prova ha usato direttamente quest’ultima funzione con il controllo
sulla creazione di attori.

Nei cinque processi la sonda ha registrato 73 eventi senza errori di
lettura segnalati da `local_coverage` e senza raggiungere il limite di eventi.
Il distacco si riproduce prima del viaggio, in assenza di utenti e senza
richieste a SHiFT. La traccia identifica la sequenza di chiusura, ma la
decisione nativa che la avvia resta da individuare. Per proseguire serve
verificare se il gioco supporti un utente di servizio indipendente dal
viewport o un viewport nativo senza finestra in modalità dedicata.
La prova non abilita annunci pubblici, inviti o sessioni online.

### Ripetere le verifiche nel laboratorio

Aggiungere le opzioni a `run_private.py` con una nuova cartella di controllo
e le verifiche di isolamento o di profilo online già previste dal supervisore.

| Opzioni | Scopo |
|---|---|
| `--inspect-offline --caverns-preflight --local-user` | Controllare la permanenza dell’utente a Caustic Caverns senza rete. |
| `--spark-only --caverns-preflight --local-user` | Ripetere il controllo con Steam online. Consentire una richiesta Spark solo con l’utente ancora registrato. |
| `--spark-only --caverns-preflight --local-user --local-menu` | Eseguire la prova solo in MenuMap, con viaggio bloccato. |

I risultati sono negli eventi `local_step`, `local_registered`, `local_edge`,
`local_check`, `local_pair`, `local_initial`, `local_view_api`, `local_view_only`,
`local_coverage` e `local_finish`. Le varianti con
protezione degli oggetti, associazione del controller, collegamento al
viewport o scelta automatica sono escluse dal percorso online. Il profilo
non usa credenziali sulla riga di comando, non
carica un personaggio e non modifica il normale avvio LAN.

## Avvio senza finestra e prova SHiFT senza viewport

### Ricerca di una superficie nativa

Il 2 gennaio 2027, tre avvii del dedicato Windows in una VM isolata
hanno raggiunto Caustic Caverns con zero giocatori e quattro posti.
Ogni avvio è stato osservato dopo la verifica dei DLC in MenuMap e poi
a destinazione. Nessuna chiamata a `CreatePlayer`, nessuna assegnazione a
`GameViewport`, nessuna modifica alla modalità di rete del gioco.

| Opzione di laboratorio | Parametro aggiunto | Engine.Client | GameViewportClient | LocalPlayer |
|---|---|---:|---:|---:|
| `--surface-mode baseline` | nessuno | 0 | 0 | 0 |
| `--surface-mode offscreen` | `-RenderOffScreen` | 0 | 0 | 0 |
| `--surface-mode nullrhi` | `-NullRHI` | 0 | 0 | 0 |

I numeri contano le istanze effettive, escluse quelle predefinite, in entrambe
le mappe. Anche i riferimenti `Engine.Client` e `Engine.GameViewport`
erano vuoti. Le opzioni sono esperimenti ispirati alla
[guida di Unreal Engine 5](https://dev.epicgames.com/documentation/unreal-engine/unreal-engine-command-line-arguments-reference?lang=en-US).
La [guida UDK di UE3](https://docs.unrealengine.com/udk/Three/CommandLineArguments.html)
non le elenca. Il risultato è compatibile anche con un gioco che le ignora.
Nessuno dei due parametri è stato aggiunto al normale comando di avvio.

La sonda ha esaminato 3.428 classi e 20.120 funzioni per lettura.
Le sei letture hanno restituito gli stessi 43 risultati, senza errori o
troncamenti. Sono 8 classi, 19 corrispondenze per nome e 16 uscite o valori
di ritorno per tipo. Una funzione può comparire in più categorie.
Tra i risultati figurano `TextureRenderTarget2D.Create` e funzioni per
recuperare un viewport. Creare una texture non dimostra che il motore
abbia associato una superficie nativa alla finestra di gioco.
Non è emerso un metodo esplicito per creare un viewport senza finestra.
L’inventario è limitato alle dichiarazioni caricate e ai pacchetti
selezionati. Non legge puntatori e non copre il codice nativo non esposto.

Per ripetere il confronto, aggiungere una sola opzione della tabella a
`run_private.py --inspect-offline --caverns-preflight` con una nuova
`--control-dir` per avvio. Il registro contiene due eventi `surface_scan`.
Il profilo vieta l’abbinamento a una prova con utente locale o rete online.

### Richiesta SHiFT senza viewport

Con Steam online nella VM, Cloud del gioco disattivato e nessun inoltro
pubblico, il profilo `--spark-only --caverns-preflight --trace-decision`
permette una sola richiesta ordinaria `StartSparkInitialization` sullo
slot primario. Prima e durante la prova verifica il contesto dedicato con
quattro posti liberi, senza viewport, client video, giocatore locale,
controller, identità replicate o sessione. L’avvio privato o pubblico
di una partita è escluso da questo profilo.

La sonda temporanea ascolta le funzioni esposte dal gioco all’interno
di `InitWithController` e `StartProcess` sullo stesso thread. Registra
l’ordine dei controlli, esiti booleani, presenza degli oggetti e stato
normalizzato del login. Non registra gli argomenti delle chiamate.
I controlli aggiuntivi sull’account sono fatti fuori da questa finestra,
con eventi separati `sp_no_view`. La sonda si sgancia al ritorno della
chiamata, anche in caso di eccezione. I risultati restano limitati
alle chiamate osservabili tramite il sistema di eventi del gioco.

In due avvii distinti, ogni processo ha eseguito una sola richiesta.
Il primo ha registrato il flusso ordinario. La sonda aggiuntiva non era
disponibile. Nel secondo avvio, la versione corretta ha riutilizzato i
confini della chiamata già osservati da `sp_timeline` e ha installato e
rimosso 16 osservatori aggiuntivi. La sonda non ha segnalato errori, troncamenti, interruzioni o chiamate
rimaste aperte.
I tentativi preliminari fermati dal controllo del profilo o dalla sonda
prima di `sp_request` sono esclusi da questi due avvii.

| Evidenza del secondo avvio | Esito |
|---|---|
| Login della piattaforma | `LS_LoggedIn` |
| Chiamate osservate | `InitWithController` termina. `StartProcess` restituisce `false` circa 2 ms dopo il suo ingresso |
| Verifiche interne | Nessuna delle 16 funzioni monitorate ha emesso un evento durante le due chiamate |
| Stato osservato | Passo 0, `IsInitializing=True`, `IsInitialized=False`, `IsDisabled=False`, `Waiting=False` |
| Account | `IsGearboxAccountSignedIn(0)` e `IsGearboxAccountAuthenticated(0)` falsi prima, dopo e alla scadenza |
| TMS | `IsTmsComplete=False` |
| Tempo massimo | 120 secondi, nessuna notifica finale di inizializzazione |

Nei due avvii la piattaforma risultava connessa in 38 letture su 38 e in
36 su 36. Il servizio non ha superato la verifica di disponibilità in
nessuna delle 74 letture. I tempi provengono dalla traccia sincrona del secondo avvio. Il registro
`sp_decision_summary` distingue il numero di osservatori installati da
quello degli eventi catturati. Il valore zero non esclude controlli nativi
interni né verifiche asincrone. Il risultato non identifica una causa
specifica del ritorno falso e non dimostra un rifiuto delle credenziali
da parte di SHiFT. Non si sono generate sessioni o inviti. Nessun posto
è stato assegnato all’host.

## Verifica senza gioco

Dalla radice del pacchetto Windows, con Python 3.12, eseguire i test sintetici e quelli portabili.

```powershell
python -B -X utf8 -m unittest discover -s experiments/windows -p 'test_*.py' -q
python -I -B -X utf8 experiments/windows/portable_tests.py
```

I test verificano la logica della sonda e le condizioni per autorizzare la prova. Per dichiarare riuscita una partita online servono un ospite effettivamente collegato e l’ingresso nel mondo. Per i proiettili va confrontato lo sparo osservato sul client con gli eventi del dedicato.
