# BL2 Dedicated Linux

**Diagnosi del ritorno a The Dust.** In [tre ulteriori giri sulla VPS](experiments/diagnosi50/README.md) l'andata automatica è riuscita tre volte. Tutti i ritorni hanno richiesto una nuova ricerca LAN. In questi tentativi automatici manca la sequenza di datagrammi che precede la conferma degli oggetti negli ingressi riusciti. Il punto che avvia la chiusura resta da identificare. È disponibile una [guida per il laboratorio Windows](experiments/diagnosi50/WINDOWS.md).

**Primi quattro giri sperimentali.** Il [secondo client sulla VPS](experiments/round50/README.md) ha completato quattro giri The Dust → Sanctuary → The Dust con Gaige di livello 50. Il dedicato ha mantenuto lo stesso processo durante ciascun giro. Due andate sono riuscite in automatico. Tutti i ritorni hanno richiesto una nuova ricerca LAN. La variante si prepara in una directory separata. Il profilo ordinario mantiene bloccati i viaggi al terminale.

Per le prove con il personaggio di livello 51 sul PC Windows, vedi [diagnosi del ritorno](RITORNO-DUST.md), [andata e ritorno](ANDATA-RITORNO.md) e [primi tentativi](VIAGGIO-OSPITE.md).

## Campagna completata e stazioni su The Dust

Il profilo sperimentale `--completed-world` usa il diario di Cacciatore definitivo a livello OP0. Il salvataggio rimane fuori dal prefisso del gioco. Il lettore verifica l'integrità del file, estrae le missioni e le stazioni e lascia fuori inventario, dati personali e ricompense. I dati estratti e i registri restano nella directory di prova privata. Per riprodurre questo esperimento usare un proprio riferimento compatibile. L'archivio dei sorgenti non contiene il salvataggio.

Il riferimento per questo test ha 287 missioni completate, nessuna in corso e 73 stazioni visitate, fra cui Sanctuary e Interlude. L'ultima stazione salvata è Sanctuary. La prova avvia intenzionalmente `Interlude_P` (The Dust) per confrontare lo stesso garage delle sessioni precedenti. Il lettore è specifico per questo formato e controlla i pacchetti DLC osservati. Conservare separatamente il salvataggio di origine.

Nel laboratorio già configurato, impostare `LAB` sulla radice privata e `SAVE` sul percorso assoluto del riferimento. La prova a server vuoto si esegue con

```bash
python3 -B -I lab.py "$LAB" steam-travel --map Interlude_P \
  --refresh-before-travel --init-compatibility --world-seed --join-flow selection \
  --mission-track --early-journal --dlc-trace --discover --broadcast \
  --reference-save "$SAVE" --private-audio --compare-init --via-loader --completed-world
```

Il gioco verifica il diario anche nel mondo finale. La verifica richiede gli stati e i livelli delle missioni, i progressi, le serie di obiettivi e i sotto-obiettivi, la convalida del gestore e l'assenza di una missione selezionata. Il laboratorio legge due volte sia l'elenco delle stazioni sia il numero di bit attivi. Nel catalogo osservato due definizioni hanno nome breve `Cliffs`. Per quella collisione si sceglie la definizione di base. La sonda rifiuta ulteriori ambiguità. Le stazioni con `bSendOnly` ammettono solo partenze.

**Viaggio nativo con ospite.** Il terminale del client originale mostra Sanctuary e altre destinazioni. Confermare il viaggio verso Sanctuary ha causato un arresto di BL2 sulla VPS e la disconnessione dell'ospite. L'ultimo evento osservato è `CheckMapChangeConditions`. La posizione dell'errore nel modulo coincide con quella di due precedenti cambi mappa a server vuoto. L'ultimo evento da solo non identifica l'istruzione guasta. Evitare di confermare viaggi con giocatori fuori dalla prova controllata seguente.

### Andata e ritorno con un ospite

La variante `--travel-purge-window` modifica soltanto nella copia temporanea l'intervallo `TimeBetweenPurgingPendingKillObjects` da 60 a 180 secondi. Usarla nei due comandi sotto insieme a `--round-trip` e `--cleanup-before-rejoin`. Omettere `--lan-ip` e `--cleanup-before-departure`. Il server verifica il valore letto dal motore e mantiene il controllo a Sanctuary. A The Dust il controllo finale richiede anche almeno 190 secondi reali e di simulazione dalla richiesta di pulizia. I timeout del gioco e del canale SSH restano invariati. La sola prova a vuoto ha un limite di esecuzione più lungo per consentire questa osservazione. L'intervallo maggiore può aumentare la memoria occupata prima della pulizia. Il laboratorio conserva il limite di 4 GiB.

Per provare la pulizia prima della partenza, aggiungere `--cleanup-before-departure` a entrambi i comandi dei punti 1 e 2, mantenendo `--cleanup-before-rejoin` e il driver originale. L'opzione è incompatibile con `--lan-ip`. Dopo una selezione valida al terminale il server richiede la pulizia e attende almeno sei secondi reali e di simulazione. Attendere senza confermare di nuovo. Il ponte continua a inoltrare i pacchetti durante questo intervallo. Il trasferimento parte solo se il giocatore, il diario e la stazione superano di nuovo i controlli. Se uno dei due orologi supera 12 secondi durante la preparazione, la prova si arresta. Il campo `source_wait` nel rapporto documenta l'attesa, senza attestare il completamento interno della pulizia.

Il profilo `--round-trip` autorizza una sequenza The Dust → Sanctuary → The Dust. Usa lo stesso processo BL2, una sola ricerca LAN e un solo canale SSH. Ogni trasferimento comporta una breve interruzione della connessione di gioco e una nuova ammissione. Il server ripristina la campagna e le stazioni, richiede la pulizia della mappa ancora vuota e solo dopo le verifiche riapre il traffico. Resta necessario un personaggio di prova separato di livello 51 con arma, scudo e inventario e un backup recente.

1. Nel laboratorio configurato, aggiungere al comando della campagna completata `--route-check --guest-travel --terminal-reconnect --cleanup-before-rejoin --empty-lan-check --round-trip`. A server vuoto il ritorno è automatico. Controllare `route_verified`, `lan_retained`, `same_process` e `reopened` dopo la chiusura del laboratorio.
2. Nella prova con un giocatore aggiungere invece al comando di base `--campaign-guest --play-probe --shot-origin --instant-bullets --guest-travel --terminal-reconnect --cleanup-before-rejoin --round-trip`. Usare `prepare_lan.py` come descritto sotto per generare una nuova copia privata del client. Con BL2 già avviato da Steam, usare in PowerShell `& .\BL2-LAN.ps1 -Login utente@host -Reconnect -RoundTrip` e lasciare la finestra aperta. I due cambi di porta sono ammessi solo per lo stesso processo BL2 e dopo scambi di gioco nelle due direzioni.
3. Entrare una sola volta dalla lista LAN. Attendere `armed` per la tratta 1. A piedi al terminale scegliere Sanctuary una volta. Attendere il rientro automatico senza fare una seconda ricerca. Non confermare salti di missione o sovrascritture di altri personaggi.
4. A Sanctuary attendere `stable` per la tratta 1 e poi `armed` per la tratta 2 nel registro `guest_travel.jsonl`. Il ritorno resta bloccato fino a quel momento. Scegliere The Dust una sola volta e attendere la seconda riconnessione. Verificare in entrambe le mappe il livello, l'equipaggiamento e il movimento.
5. Attendere `stable` per la tratta 2 prima di uscire dal menu con il personaggio di prova. Per ciascuna tratta il controllo richiede due conferme del personaggio e almeno 75 secondi di simulazione e di tempo reale dopo la seconda conferma. Un terzo viaggio resta bloccato. Il comando `python3 -B -m reconnect_evidence --roundtrip trial-XXXXXXXX/observer` mostra gli esiti delle due tratte separatamente. Sostituire il nome della cartella con quello indicato dal laboratorio. Verificare anche `same_process`, `reconnect_traffic`, `rejoined` e `sustained` nel risultato finale.

Con `--round-trip` la prima partenza è abilitata dopo almeno 40 secondi di tempo reale e di simulazione dal rilevamento del personaggio equipaggiato a The Dust. Il server riparte da zero se durante un controllo il giocatore manca o perde i requisiti. Le richieste anticipate non vengono accodate. Il registro indica la prima lettura con `first_equipped` e la durata con `first_wait`. Prima di usare il terminale attendere comunque `armed`.

Il server richiede una pulizia a mappa vuota per tratta. L'evento `cleanup_requested` non garantisce che il motore abbia eliminato tutti gli oggetti in sospeso. Le righe `network_counts` riportano solo il numero di oggetti rilevati per classe. Un valore nullo indica che la lettura non era disponibile.

Nel profilo standard di andata e ritorno il server attende almeno 10 secondi, sia reali sia di simulazione, fra la selezione idonea del personaggio e la richiesta di avvio rapido. Se il personaggio perde i requisiti, il conteggio ricomincia alla successiva verifica positiva. In `reconnect_evidence --roundtrip`, il campo `selection_wait.verified` attesta l'attesa sui due orologi e il timer da cinque secondi.

Per lasciare concludere il conto alla rovescia di BL2 a entrambe le destinazioni aggiungere `--native-rejoin` soltanto alla prova con ospite. Il primo ingresso rimane invariato. In questa variante `selection_wait.mode` vale `native` e `verified` segnala che il laboratorio ha osservato un timer originale fra 6 e 120 secondi senza chiedere l'avvio rapido. Verificare anche `transfer_complete` in ciascuna ammissione e `sustained` per la permanenza del giocatore.

Per sperimentare un solo recupero manuale aggiungere anche `--recover-dust`. Usare lo stesso comando PowerShell di andata e ritorno. Se il ritorno automatico perde il personaggio prima della ricezione degli oggetti, attendere il menu, la chiusura del canale, il controllo dei salvataggi e la nuova indicazione `link=ready` con `recovery=true` sulla VPS. Solo a quel punto eseguire `& .\BL2-LAN.ps1 -Login utente@host` senza opzioni di viaggio e ripetere una sola ricerca LAN con il personaggio di prova. Restare a The Dust. Il risultato del recupero viene riportato a parte in `recovered_dust`. Vedi [diagnosi del ritorno a The Dust](RITORNO-DUST.md).

Il campo `admissions` confronta i contatori di `startup.jsonl` tra ingressi consecutivi e prima dell'uscita. Mostra solo intervalli conclusi. La prima e l'ultima visita a The Dust sono separate. `applied` richiede nuove chiamate osservate per personaggio, arma e inventario durante lo stesso ingresso. Una lista vuota indica dati insufficienti o incoerenti. Questi contatori descrivono gli eventi osservati sulla VPS e non provano che il PC abbia scritto un salvataggio.

### Viaggio singolo sperimentale con un ospite

Nella campagna completata con ospite, il profilo predefinito intercetta e blocca le richieste di viaggio al terminale per evitare l'arresto osservato. Anche con `--guest-travel` da solo la protezione rimane attiva. Le altre modalità e gli altri modi di cambiare zona restano fuori da questa verifica.

Il profilo sperimentale `--guest-travel --terminal-reconnect` consente un solo tentativo a piedi da The Dust verso `SanctuaryAir_P`. Il server ricontrolla il personaggio e la campagna prima di avviare il cambio mappa con `bUseSeamlessTravel=False`. Il collegamento SSH può restare aperto mentre il gioco cambia connessione. Il laboratorio scarta il traffico in ingresso durante la pausa e richiede una nuova verifica del diario e delle stazioni prima di riaprire l'accesso.

1. Aggiungere `--route-check --guest-travel --terminal-reconnect` al comando a vuoto. Attendere la chiusura del laboratorio. Proseguire solo con `terminal_ready`, `reopened` e `route_verified` veri.
2. Nella prova separata usare `--campaign-guest --play-probe --shot-origin --instant-bullets --guest-travel --terminal-reconnect`. Tenere una copia di sicurezza dei salvataggi. Dopo l'apertura del canale privato usare il client `BL2-LAN.ps1` aggiornato con `-Reconnect`. Questo parametro ammette un solo cambio di porta locale dello stesso processo BL2 entro 40 secondi dall'ultimo invio. La finestra complessiva del collegamento rimane limitata.
3. Controllare il personaggio di prova al livello 51, l'equipaggiamento e `armed` in `guest_travel.jsonl`. A piedi e fuori dal combattimento scegliere una volta Sanctuary al terminale. Lasciare aperto il canale. Evitare rientri manuali, salti di missione, sovrascritture e ulteriori viaggi.
4. `reopened` verifica il server a destinazione. `rejoined` richiede un secondo ingresso, due conferme del personaggio equipaggiato, il diario e una simulazione in avanzamento. Il controllo a vuoto attende almeno 80 secondi di simulazione a Sanctuary. Con l'ospite il successo della prova prolungata richiede anche `sustained` per almeno 75 secondi dopo la seconda conferma. Verificare separatamente sul PC se il rientro è stato automatico, se il personaggio può muoversi e quali file sono cambiati dopo l'uscita.

Con la mappa intermedia predefinita `ExampleEntry`, il tentativo con ospite è fallito sia nel primo esperimento con viaggio assoluto sia in quello con viaggio relativo. Il secondo ha registrato il rientro di `ClientTravel` e la fine della prima richiesta `GetSeamlessTravelActorList`. Il gioco sulla VPS ha avviato la mappa intermedia e si è chiuso prima di confermare la destinazione. Il PC ha mostrato una parte della città. Nei due confronti i tre file del PC sono rimasti identici.

La variante separata `--loader-transition` richiede `--guest-travel`. Nella sola copia di configurazione montata nel laboratorio usa `TransitionMap=Loader.umap`. A vuoto il registro del gioco ha confermato entrambe le tratte attraverso Loader. Con ospite anche questo percorso si è arrestato nella mappa intermedia, nella stessa posizione dei due tentativi precedenti. I tre salvataggi sono rimasti identici. `transition_count` misura le tratte con una mappa intermedia dopo la prima apparizione di The Dust.

### Controlli del rientro senza PC

Per ripetere il controllo prolungato, aggiungere al comando a vuoto della campagna completata

```bash
--route-check --guest-travel --terminal-reconnect --cleanup-before-rejoin --empty-lan-check
```

`--cleanup-before-rejoin` richiede una sola pulizia degli oggetti dopo il ripristino a destinazione, con zero giocatori e in fase di selezione. Omettere il parametro per mantenere la gestione ordinaria. `--empty-lan-check` verifica le proprietà della sessione LAN sulla rete di loopback del laboratorio alla partenza, alla riapertura e dopo almeno 80 secondi. Il controllo esclude il ponte per ospiti e richiede `lan_retained`. La verifica esterna della lista sul PC rimane separata.

Per confrontare prove già concluse, dalla cartella dei sorgenti eseguire `python3 -B -m reconnect_evidence trial-*/observer` oppure passare solo le cartelle `observer` di interesse nell'ordine desiderato. Il comando legge i due registri locali e stampa valori aggregati in secondi. `map_at_logout` usa il tempo di simulazione della mappa. `connected_for` usa il tempo trascorso fra il secondo ingresso e l'uscita. Il valore `rejoined=false` comprende anche i casi in cui i registri sono incompleti o la prova non prevede ospiti.

### Prove separate senza ingresso di giocatori

Aggiungere al comando precedente la variante desiderata.

| Opzione | Che cosa verifica |
|---|---|
| `--route-check` | Esegue un itinerario fisso con `ServerTravel` da The Dust a Sanctuary in volo e ritorno. Nessun canale per il PC. |
| `--refresh-dynamic` | Disattiva e riattiva la visibilità di `Interlude_Dynamic` dopo la convalida del diario. Mantiene il livello caricato e osserva le serrande senza muoverle. |
| `--garage-event` | Prova isolata a server vuoto. Chiede al gestore della missione di Roland di inviare l'evento identificato sulla mappa. Richiede un unico ricevente e una missione già completata. |
| `--garage-check` | Prova separata alle stesse condizioni. Interroga il ricevente della mappa con il controllo preventivo di BL2. Prosegue solo in caso di esito positivo. |
| `--listing-only` | Consente al PC di cercare la partita tramite il canale SSH esistente. Il ponte sulla VPS esclude i datagrammi di gioco e termina entro 20 secondi dalla prima risposta inoltrata. Utilizzabile anche con `--refresh-dynamic`. |

Per la ricerca attendere `link=ready` con `search_only=true`, poi eseguire il client LAN esistente e aprire **Trova partite**. Annotare livello e modalità, senza selezionare la partita. La chiusura del canale dopo la ricerca è prevista. `listing_verified` indica una risposta inoltrata e l'assenza di ingressi. I valori mostrati a schermo vanno verificati dal PC.

Il primo viaggio a vuoto ha caricato il pacchetto `SanctuaryAir_P` lasciando inattivi tutti i livelli secondari. La variante corretta richiede esplicitamente Audio, Combat, Dynamic, FX, Light e Side se nessuno è richiesto. Lascia invariato il livello Px. Ciascun mondo ha un nuovo gestore delle missioni, quindi il laboratorio ripristina i dati del riferimento e verifica di nuovo il risultato. L'itinerario ha superato le tre verifiche con 287 missioni, 73 stazioni e zero personaggi. Il controllo finale richiede anche campioni indipendenti del tempo di simulazione in avanzamento nelle tre tappe. Questo percorso a server vuoto non trasferisce il personaggio di un ospite e non salva nuovi progressi.

La partita vuota lasciava `HostExpLevel` e `PlayThrough` a zero anche dopo il ripristino della difficoltà. Il profilo completato ora imposta sull'oggetto della nuova sessione il livello del riferimento e la modalità del mondo convalidato. Controlla entrambe le letture prima della creazione della sessione e in due campioni successivi. Non modifica il livello dell'ospite, le statistiche dei nemici o le impostazioni predefinite della classe. Il valore nell'elenco da solo non dimostra l'adattamento dei nemici ai giocatori presenti.

Il client originale ha confermato il passaggio da livello 0 in Normale a livello 50 in Cacciatore definitivo nella lista LAN. Il ponte ha inoltrato una ricerca e una risposta. Il contatore dei datagrammi di gioco è rimasto a zero in entrambe le direzioni.

Nella stessa prova il livello Dynamic è stato prima nascosto, poi riattivato con il diario convalidato. Le serrande sono rimaste nella posizione iniziale. La sonda ha trovato un collegamento diretto dalla classe `WillowSeqEvent_MissionRemoteEvent` associata alla missione di Roland verso l'animazione comune alle due serrande. Il ricevente era abilitato e registrato. Il contatore di attivazione era a zero prima e dopo il ripristino della visibilità.

La prova `--garage-event` esclude tutte le modalità con un collegamento al PC e le altre varianti sperimentali sulla mappa. Verifica prima il mondo, il diario, la firma del metodo e i collegamenti del ricevente. Recupera il nome dell'evento in memoria. Effettua al massimo una richiesta al gioco, senza modificare direttamente porte, collisioni o stato della missione. Attende almeno dieci secondi di simulazione prima di ripetere i controlli del diario e delle stazioni e confrontare entrambe le serrande.

Il primo controllo si è fermato prima dell'invio perché il numero locale dell'animazione era ambiguo. La selezione ora richiede anche il collegamento a entrambe le serrande. Nella prova successiva il metodo `RunMissionCustomEvent` è rientrato. Dopo circa 12 secondi il contatore dell'evento era ancora a zero e le due serrande erano ferme. Le verifiche di diario e stazioni sono riuscite. La prova ha riportato `no_door_motion` senza aprire il canale di gioco.

In una sessione separata, `--garage-check` ha verificato la firma di `Engine.SequenceEvent:CheckActivate`. Con il mondo come origine, nessun attore istigatore e il parametro di prova attivo, il gioco ha restituito `false`. Il conteggio delle attivazioni è rimasto a zero e il laboratorio ha chiuso la prova senza richiedere l'apertura. Questa misura riguarda soltanto le condizioni a server vuoto. Rimane da confrontare il contesto dell'evento nella LAN ordinaria, inclusi origine, istigatore e momento dell'attivazione.

Per una prova privata con un solo ospite, usare un personaggio di test separato di livello 51 con backup verificato. Aggiungere insieme `--campaign-guest --play-probe --shot-origin --instant-bullets`. Prima del collegamento attendere `completed_world`, `campaign_ready` e `link=ready`. Non accettare salti di missione o sostituzioni di altri personaggi. Confrontare i file dei personaggi sul PC prima e dopo l'uscita. Il canale SSH resta riservato al laboratorio.

Nel collaudo senza ospiti, dopo il caricamento delle sei parti di The Dust il gioco ha conservato i 287 stati, i livelli, i contatori e le serie di obiettivi e sotto-obiettivi. Il metodo del gioco ha registrato 73 nomi e 73 bit attivi. Dieci definizioni erano riservate alla partenza. Le due serrande del garage erano ferme nella posizione iniziale.

Le varianti diagnostiche `--first-layer` e `--defer-scenes` sono riservate al server vuoto e si escludono a vicenda. La prima ha tentato il ripristino appena attivo il livello audio. La seconda ha rinviato l'attivazione di Combat e Dynamic sino al caricamento di tutti i livelli richiesti, ripristinando poi entrambe le richieste di visibilità. In entrambi i casi il gestore ha restituito `false` prima delle registrazioni delle missioni. Entrambe le prove si sono fermate prima dell'ingresso.

## Esperimento con Loader sul dedicato

Con `--via-loader` il server passa da `MenuMap` a `Loader`, ripristina il diario e chiede al gioco un secondo `ServerTravel` verso `Interlude_P`. Il mondo finale è distinto da `Loader`. Nella LAN normale, invece, il gioco conserva `Loader` e vi carica il livello persistente. Il test permette di separare l'ordine del ripristino dalla presenza di un giocatore locale.

Per una verifica senza ospiti, definire `LAB` e `SAVE` come nella sezione sul diario ed eseguire nel laboratorio privato

```bash
python3 -B -I lab.py "$LAB" steam-travel --map Interlude_P \
  --refresh-before-travel --init-compatibility --world-seed --join-flow selection \
  --mission-track --early-journal --dlc-trace --discover --broadcast \
  --reference-save "$SAVE" --private-audio --compare-init --via-loader
```

Per la prova autorizzata con un solo personaggio di test, aggiungere insieme `--campaign-guest --play-probe --shot-origin --instant-bullets`. Usare un backup separato sul PC. Il canale si apre solo dopo i controlli in assenza di giocatori. Richiedere le conferme `loader_confirmed`, `campaign_ready` e `link=ready` prima dell'ingresso.

In `observer/loader.jsonl` la fase `retained` certifica la seconda lettura sul mondo finale. Confrontare con `startup.jsonl` per gli stati, i gruppi di obiettivi e i progressi delle 16 missioni, e con `compare.jsonl` per l'ordine delle registrazioni. L'opzione usa la proiezione della campagna di riferimento, senza ripresa dei progressi di altri esperimenti. Il controllo delle serrande osserva il comportamento del gioco senza attivare interruttori o alterare collisioni.

Le due conferme `loader_confirmed` ed `early_journal` sono distinte. La prima richiede la convalida su Loader, una campagna verificata e stabile sul mondo di arrivo e una lettura a server vuoto aggiornata. La seconda indica se il ripristino sul mondo di arrivo ha preceduto le prime registrazioni osservate di entrambe le missioni. Una registrazione anticipata della mappa viene annotata e consente di misurarne gli effetti con l'ospite solo a diario completo.

### Verifica delle stazioni visitate

Per una verifica senza ospiti aggiungere `--station-check` al comando con `--via-loader`. L'opzione è incompatibile con le opzioni di ingresso. Legge dal riferimento le [stazioni visitate e l'ultima stazione](https://github.com/gibbed/Gibbed.Borderlands2/blob/e7afdaf45265024725d55d9d19dfee5ce077ff2b/projects/Gibbed.Borderlands2.ProtoBufFormats/WillowTwoSave/WillowTwoPlayerSaveGame.cs#L534-L549) senza modificare il file. La verifica riguarda il riferimento di Interlude. Per ogni nome si richiede una sola definizione nel catalogo di base, con una sola eccezione per `GD_Anemone_FastTravel.SanctuaryIntro`. Quando un nome del catalogo di base compare anche nel pacchetto Sage, il test usa la definizione di base. Qualsiasi altra ambiguità ferma la prova.

Il controllo confronta `FastTravelLocations` prima e dopo l'inizializzazione e alla seconda lettura, con i conteggi della maschera di rete. Una prova valida richiede corrispondenza delle località e fase `retained` nel file `observer/loader.jsonl`. Il laboratorio non cancella le località esistenti, non esegue spostamenti e non indica come selezionabile una destinazione dal solo conteggio lato server.

Nel test a server vuoto il mondo è passato da 0 a 26 nomi del riferimento e 26 bit attivi. Le due letture distano circa 12 secondi. Quattro stazioni avevano `bSendOnly`. Dopo questa prova il filtro è stato ristretto al percorso Anemone osservato. Restano da verificare la replica sul client e il viaggio di andata e ritorno.

## Confronto tra LAN normale e dedicato

[Risultati e limiti del confronto su Interlude](CONFRONTO-MONDO.md)

Le due prove usano la stessa copia di riferimento, senza ripresa dei progressi di altri esperimenti. Eseguire i comandi separatamente nel laboratorio privato. Definire `LAB` e `SAVE` come indicato nella sezione sul diario. L'uscita virtuale, la rete e il prefisso sono isolati. La LAN normale richiede il menu privato e un host locale di prova. Il dedicato non crea un giocatore locale.

```bash
python3 -B -I lab.py "$LAB" steam-menu --listen-guest --menu-view \
  --dlc-trace --discover --broadcast --reference-save "$SAVE" \
  --private-audio --compare-init
```

```bash
python3 -B -I lab.py "$LAB" steam-travel --map Interlude_P \
  --refresh-before-travel --init-compatibility --world-seed --join-flow selection \
  --mission-track --early-journal --campaign-guest --play-probe --shot-origin --instant-bullets \
  --dlc-trace --discover --broadcast --reference-save "$SAVE" \
  --private-audio --compare-init
```

Il laboratorio lascia `observer/compare.jsonl` nella cartella locale di ogni prova. Su due prove chiuse con ospite, usare `python3 -B compare_summary.py "$LAN/observer/compare.jsonl" "$DEDICATO/observer/compare.jsonl"` indicando le due cartelle. L'analisi distingue attesa, ingresso e partita fino alla prima uscita. I conteggi per attore sono osservazioni ripetute dello stesso mondo. I contatori di dialogo sono cumulativi per processo. Per confrontare le battute usare gli incrementi fra i campioni e la copertura degli eventi. Un valore mancante indica che la misura non era disponibile.

Se nella stessa cartella è presente anche `world.jsonl`, la sezione `clock` confronta il tempo simulato con il tempo reale fra `PostLogin` e l'inizio di `Logout`. Il secondo intervallo parte dal primo campione almeno 40 secondi dopo l'ingresso. Si escludono cambi mappa, ingressi multipli e salti all'indietro dell'orologio. La misura può includere pause e variazioni della velocità di gioco. Per misurare il ping o la frequenza dei fotogrammi servono altri strumenti.

## Diario dell’ospite su Interlude

Il laboratorio usa il gioco Windows originale con Proton su Linux. Mantiene un solo posto LAN per il personaggio di prova, senza giocatori locali e senza GPU. Steam resta offline e il lanciatore verifica che Steam Cloud sia già disattivato. Usare un backup separato sul PC. Il gioco può salvare il personaggio dell’ospite alla normale uscita.

Nel primo ingresso del 30 dicembre la selezione del diario ha funzionato per entrambe le missioni attive. Il primo obiettivo è comparso sullo schermo dopo il cambio di missione. Il contatore delle parti per Roland è passato da 0 a 2 su 5. Alla rampa sono cambiati i primi due obiettivi di «Troppo vicino per i missili». La verifica sul diario riguarda 16 stati e i relativi contatori. Una delle due missioni attive ha mantenuto il livello 50 calcolato dal gioco a fronte di 51 nel riferimento.

Per ripetere l’esperimento dalla cartella dei sorgenti, impostare `LAB` sul percorso della cartella privata che contiene `home`, `session` e `os`. Impostare `SAVE` sul percorso assoluto della copia privata di `Save0001.sav`. Il comando completo per un ospite è

```bash
python3 -B -I lab.py "$LAB" steam-travel --map Interlude_P \
  --discover --broadcast --dlc-trace --refresh-before-travel --init-compatibility \
  --reference-save "$SAVE" --world-seed --join-flow selection --mission-track \
  --early-journal --private-audio \
  --campaign-guest --play-probe --shot-origin --instant-bullets
```

* `--mission-track` controlla la missione selezionata prima di permettere l’ingresso. In partita osserva le richieste effettive dell’ospite dopo la chiamata del gioco. Accetta solo una delle missioni attive del riferimento con gruppo valido e chiede al motore di sincronizzarla. I contatori avanzano attraverso il gioco.
* `--early-journal` anticipa l’inizializzazione solo se il gestore ha già convalidato i dati. In caso contrario rimane la verifica ordinaria sul timer. Per un controllo a server vuoto omettere l’ultima riga e la barra inversa precedente.
* `--resume-journal trial-xxxxxxxx` è facoltativo. Indicare il nome locale di una prova completata con la stessa proiezione della campagna e con uscita registrata. Si può ripetere l’opzione in ordine cronologico. Ogni sessione deve iniziare nello stato finale della precedente. Il laboratorio legge i dati e copia in memoria soltanto i progressi parziali ammessi per le due missioni provate, senza riscrivere il file dell’host. Restano esclusi missioni concluse, ricompense, obiettivi successivi alla rampa e cambi di mappa.
* `--private-audio` usa PipeWire e WirePlumber del laboratorio su un’uscita virtuale privata. Applica le impostazioni audio alla copia temporanea, senza accesso ai dispositivi del sistema. Le sonde per IA e dialoghi misurano parte dell’attività del motore a intervalli. Le battute brevi possono sfuggire ai campioni.

Sul secondo ingresso la partita ha ripreso le due parti su cinque e il gruppo di obiettivi successivo alla rampa. La ricostruzione delle due sessioni consecutive è stata verificata in memoria. Il garage è rimasto chiuso. L’uscita virtuale non ha ricevuto flussi nei campioni e il PC sentiva gli effetti ma nessuna battuta dopo «Parla». Deathtrap era immobile in 19 confronti consecutivi. Non sono state forzate porte, battute o azioni dell’IA.

Non pubblicare le directory di prova, i prefissi, i salvataggi o i log grezzi. Gli esperimenti seguenti documentano le versioni precedenti del laboratorio.

## Prova di tiro senza host

**Risultati del 30 dicembre 2026.** In due ingressi LAN su `Interlude_P` con un ospite di livello 51 e zero giocatori locali, le due modifiche hanno risolto problemi distinti.

| Prova | Riscontro |
|---|---|
| Solo `--shot-origin` | Tutti e cinque i razzi misurati sono partiti dall’origine della mira entro la precisione del registro. Il PC ha confermato il tiro anche dopo lo spostamento. L’arma normale continuava a non colpire il nemico osservato. |
| Anche `--instant-bullets` | Il server ha convertito 235 tiri leggeri. Il PC ha confermato gli impatti e il danno. Il lanciarazzi era ancora allineato secondo il PC. In questo secondo registro mancano campioni distinti di razzi. |
| Granate invariate | Su sei esplosioni ci sono due notifiche di danno positivo e una a zero. Il giocatore ha confermato danno in un lancio isolato. Non è possibile attribuire tutti gli scoppi al bersaglio osservato. |

L’opzione istantanea è sperimentale. Resta da ripristinare il volo dei proiettili leggeri nel gestore nativo e verificare altre armi, classi e mappe. Le prove non attestano il funzionamento degli obiettivi di missione.

Su `Interlude_P` usare una sola copia di prova di livello 51 sul PC, con backup verificato. Il comando usa il laboratorio privato descritto sotto. `SAVE` contiene il percorso assoluto del riferimento dell’host.

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Interlude_P --discover --broadcast \
  --dlc-trace --refresh-before-travel --init-compatibility \
  --reference-save "$SAVE" --world-seed --join-flow selection --campaign-guest \
  --play-probe --shot-origin
```

`--shot-origin` abilita la correzione solo in questo avvio. Il canale attende la conferma delle sette registrazioni in `origin.jsonl`. Il timer di selezione breve rimane attivo e l’esperimento di selezione della missione viene escluso. Per tornare alla selezione ordinaria senza correzione rimuovere entrambe le opzioni dell’ultima riga.

Nel singolo tiro del giocatore il server confronta il risultato di `InstantFireStartTrace` con l’origine fornita a `GetAdjustedAim`. Se concordano entro 0,1 unità e l’origine dista al massimo 160 unità dal personaggio, la funzione `GetPhysicalFireStartLoc` riceve come valore di ritorno una copia del punto di mira iniziale. Questo limite è una precauzione sperimentale per il personaggio a piedi. La verifica riguarda la stessa arma equipaggiata, la stessa chiamata di tiro e il solo giocatore remoto con inventario caricato. Un tiro può generare più proiettili. Al termine del tiro la copia viene scartata. Il motore mantiene il controllo della dispersione, della velocità, delle collisioni e dei danni.

In `origin.jsonl`, `used` conta le sostituzioni per chiamata. `native_trace_gap` misura lo scarto fra l’origine fisica originale e l’inizio della mira. `spawn_trace_gap` misura la distanza tra il proiettile restituito e quel punto. I valori sono distanze in unità di gioco, un valore nullo indica che la misura manca. Il campionamento dell’origine originale è limitato ai primi 16 tiri per percorso, una misura per tiro. Per i colpi leggeri verificare anche gli impatti dal PC. Le chiamate al gestore da sole non dimostrano un impatto.

Per ripetere il confronto, attendere il segnale di disponibilità e collegare il PC dal menu LAN. Provare colpi leggeri su una parete, poi un razzo verso una superficie lontana. Spostarsi lateralmente di alcuni metri, fermarsi e ripetere con la stessa arma. Non cambiare mappa. Uscire normalmente con il solo personaggio di prova e controllare i salvataggi. La prova non rende persistente la campagna del mondo.

### Impatto istantaneo e granate

L’opzione aggiuntiva `--instant-bullets` sperimenta il percorso `EWWFT_HitScan` del motore per i tiri `EWWFT_Bullet` del personaggio di prova. Richiede `--shot-origin`. Per la durata della chiamata sincrona a `FiringModeDefinitionFire` viene cambiato il tipo nella definizione in memoria. Un blocco `finally` lo ripristina. I campioni `instant` e `restored` indicano l’esecuzione di quel percorso e il ripristino. I fasci, i razzi e le granate restano esclusi dalla conversione. L’impatto istantaneo elimina il tempo di volo e può cambiare il comportamento di armi con effetti speciali. Per disattivarlo omettere il parametro al successivo avvio.

Il file privato `throws.jsonl` osserva il lancio e l’esplosione delle granate e alcuni eventi di danno. `requested` è il danno richiesto al motore. `health_loss` e `shield_loss` confrontano i valori del bersaglio prima e dopo la chiamata. Gli eventi di danno possono provenire da più fonti, inclusi effetti nel tempo. Conviene separare nel tempo le raffiche e le granate. Un campione mancante non equivale a zero danni.

Nel collaudo le raffiche avevano già esaurito i campioni di salute prima del primo lancio. La versione successiva del rilevatore, verificata solo con test sintetici, riserva fino a sei misure di `TakeRadiusDamage` per finestra di otto secondi dopo il lancio, fino a 32 in totale. `after_throw` indica la vicinanza nel tempo. `inside_radius` identifica la chiamata di danno ad area in cui si è verificata una notifica del modulo granate. Confrontare `health_loss` e `shield_loss` di quella chiamata. Evitare di sommare questi valori a quelli delle chiamate annidate di `TakeDamage`.

Il codice usa [le funzioni di registrazione di UnrealSDK](https://github.com/bl-sdk/willow2-mod-manager/blob/master/stubs/unrealsdk/hooks/__init__.pyi) e una [copia autonoma della struttura vettoriale](https://github.com/bl-sdk/willow2-mod-manager/blob/master/stubs/unrealsdk/unreal/_wrapped_struct.pyi) valida per il singolo tiro.

## Personaggio ospite su Interlude_P

**Due ingressi riusciti con un ospite di livello 51 e zero giocatori locali.** Il personaggio di prova ha conservato il livello e ha ricevuto l’equipaggiamento. A ogni uscita è cambiato soltanto il suo file sul PC. Il server esegue il gioco originale Windows tramite Proton su Ubuntu. Queste prime prove hanno mostrato difetti di tiro e di selezione delle missioni.

Il primo confronto sulla stessa mappa aveva dato livello 51 in LAN e livello 1 sul dedicato. La creazione del canale di salvataggio avveniva in entrambi i casi. Sul dedicato `StartGameState` rimaneva a 0. Con `--join-flow selection` il server vuoto chiama due volte `WillowGameInfo.UpdateStartGameState()` e verifica il passaggio da 0 a 1 e poi a 2 sia nel gioco sia nel GameReplicationInfo (GRI). Il collegamento attende la conferma di `SGS_CharacterSelect`, dei 36 contenuti, del diario e dell’assenza di personaggi locali.

Nei due ingressi, `PlayerWaiting.WaitForGRI` ha chiamato `ClientPublishCachedSaveGameToPRI`. La risposta del PC a `ServerUpdatePRIWithSaveGame` ha aggiornato il livello prima della creazione del personaggio. Dopo la selezione, `BeginStartGame` ha chiamato `ClientApplySaveGame`. Il riepilogo `publication` distingue la richiesta, la risposta e le applicazioni al giocatore, alle armi e all’inventario. Il codice di uscita generale del laboratorio misura l’ingresso e il ciclo di vita della sessione.

Nella LAN normale il registro precedente documenta la pubblicazione. Il mondo esterno `Loader` è compatibile con il percorso attraverso `PlayerLobby`, che pubblica i dati all’ingresso nello stato. Il chiamante effettivo nella LAN normale richiede conferma. La diagnostica aggiunta in `--listen-guest` osserva il solo ospite su Interlude e registra, se disponibili, lo stato del controller e le chiamate annidate in `join.jsonl`.

I comandi richiedono l’ambiente privato descritto più avanti, il percorso assoluto del riferimento in `SAVE`, un backup verificato e un personaggio di prova separato sul PC. Si eseguono uno per volta.

**Dedicato con selezione del personaggio**

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Interlude_P --discover --broadcast \
  --dlc-trace --refresh-before-travel --init-compatibility \
  --reference-save "$SAVE" --world-seed --join-flow selection --campaign-guest
```

Per un controllo a vuoto togliere `--campaign-guest`. A server vuoto, `--join-flow observe` lascia invariato lo stato iniziale dopo la preparazione della campagna. Con un ospite, attendere `link=ready` prima di avviare il canale privato e la ricerca LAN dal menu. La prova copre un solo ingresso per avvio. Il ritorno automatico dallo stato 4 alla selezione dopo l’uscita rimane da verificare.

Per ripetere la seconda prova aggiungere `--play-probe` al comando con ospite. Questa opzione è specifica per il personaggio di prova di livello 51. Dopo la risposta del PC e lo scambio dei dati delle missioni, il motore riceve la richiesta di usare il proprio timer breve di 5 secondi. Il tempo da `PostLogin` all’applicazione dell’inventario è passato da 123,0 a 13,8 secondi. Il laboratorio prova una volta a selezionare la missione di riferimento già in corso se il diario non ha una selezione. Non forza progressi o danni.

In `play.jsonl` i contatori sono cumulativi fino a 300 eventi per metodo e i dettagli dei singoli eventi vengono campionati. La correlazione `shot_sample` per le prime 12 chiamate valide a `ProjectileDefinitionFire` confronta le distanze fra personaggio, origine della mira, origine fisica, posizione memorizzata della bocca dell’arma e proiettile restituito. Un valore nullo indica che la misura manca. La prova del lanciarazzi ha verificato la correlazione in gioco. Resta da verificare il chiamante nella LAN normale.

**LAN normale con copia temporanea dell’host**

```bash
python3 -B -I lab.py ../phase2b steam-menu --listen-guest --menu-view \
  --dlc-trace --discover --broadcast --reference-save "$SAVE"
```

Il caricamento avviene dal menu del gioco tramite LAN e «Continua». Nella cartella di prova, `view/next` accetta un comando alla volta. Usare `snap` e verificare la cattura della finestra di BL2 prima di ciascun tasto (`up`, `down`, `left`, `right`, `enter` o `escape`). Il canale si apre solo dopo la verifica della partita con host di livello 50 e dei 29 punti di osservazione. L’attesa iniziale può durare fino a 1.400 secondi, seguita da una finestra di al massimo 795 secondi per la prova con ospite.

**Controllo storico del dedicato senza selezione su Interlude_P, livello 1**

```bash
python3 -B -I lab.py ../phase2b steam-travel --map Interlude_P --discover --broadcast \
  --dlc-trace --refresh-before-travel --init-compatibility \
  --reference-save "$SAVE" --world-seed --campaign-guest
```

Per questa mappa il riferimento deve indicare la stazione `Interlude`. Il gioco riceve i dati supportati della campagna senza avere accesso al salvataggio dell’host. Se il livello è errato, evitare di salvare il personaggio. Non usare il valore remoto di `Backpack` come prova dello stato dello zaino sul PC.

## Prima prova LAN con campagna e DLC su Glacial_P, senza selezione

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

1. Dalla cartella dei sorgenti sulla VPS usare `python3 -B -I prepare_lan.py ../BL2-LAN.ps1` e trasferire sul PC la copia generata nella cartella superiore. Specificare un percorso nuovo. Il modello nel repository contiene il segnaposto `__BL2_HELPER__` e va preparato prima dell'uso. La copia generata include il percorso privato dell'assistente SSH e va conservata fuori dal repository.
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

Per confrontare il caricamento del personaggio con il driver IP nella campagna completata, aggiungere `--lan-ip` a entrambe le prove `--round-trip` descritte sopra. Con questo profilo, prima dell'apertura iniziale e di ogni riapertura, il laboratorio richiede un solo `IpDrv.TcpNetDriver` e zero `IpNetDriverSteamworks` visibili alla sonda. Un conteggio non disponibile interrompe la prova. Il client Windows usa lo stesso script. Per tornare al driver predefinito omettere `--lan-ip` in una nuova sessione.

Nel rapporto di `reconnect_evidence --roundtrip`, `admissions` separa i tre ingressi. I tempi facoltativi `seconds_from_prelogin` indicano quando il server ha osservato la prima chiamata di ogni metodo in quell'ingresso. `apply_to_logout` misura i secondi tra `ClientApplySaveGame` e l'inizio dell'uscita, se presenti entrambi. Queste misure non sostituiscono le verifiche di livello, arma e permanenza. Vedi [diagnosi del ritorno a The Dust](RITORNO-DUST.md).

Con il driver IP il terzo tentativo ha raggiunto ancora `PreLogin` con `ErrorMessage` vuoto, senza completare l’ingresso. Il PC ha inviato 11 datagrammi e il server ha risposto con 103. Il cambio di driver non ha risolto l’errore di SHiFT.

Il riepilogo distingue `dedicated` e `one_peer`. Per le modalità Steam il codice di uscita 0 indica che le evidenze richieste sono presenti. Il codice 2 indica mancato avvio del gioco, 3 indica evidenza insufficiente e 4 segnala un problema di chiusura del client. Dopo le prove è stato aggiunto il codice 5 per le sessioni `--guest` che raggiungono la modalità dedicata senza completare l’ingresso di un giocatore. `check` restituisce 0 quando il controllo dell’ambiente riesce.

Il repository contiene soltanto sorgenti del laboratorio, documentazione e test. Nessun eseguibile commerciale, asset, profilo, salvataggio, registro o dato di accesso viene distribuito.

### Riferimenti

La [documentazione sui parametri di UE3](https://docs.unrealengine.com/udk/Three/CommandLineArguments.html) e la [panoramica di rete di UE3](https://docs.unrealengine.com/udk/Three/NetworkingOverview.html) descrivono il motore. Il supporto effettivo nella versione commerciale di BL2 richiede conferma sperimentale. La [FAQ di Aspyr](https://support.aspyr.com/hc/en-us/articles/360020727692-Borderlands-2-Linux-FAQ) illustra i limiti di compatibilità tra edizioni native.

Per l'esperimento LAN si vedano [OnlineGameInterfaceImpl di UDK](https://wiki.beyondunreal.com/UE3%3AOnlineGameInterfaceImpl_%28UDK%29) per la creazione asincrona e [Winsock](https://learn.microsoft.com/windows/win32/winsock/using-so-reuseaddr-and-so-exclusiveaddruse) per i limiti della condivisione di una porta.
