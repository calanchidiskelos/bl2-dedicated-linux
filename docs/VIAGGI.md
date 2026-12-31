# Viaggi rapidi tra The Dust e Sanctuary

[Stato del progetto](../README.md) · [Rapporti](rapporti/README.md)

Questa guida usa il profilo di base con un ospite di livello 51 sul PC. Configurare il [laboratorio Linux](LABORATORIO.md) prima di iniziare. Per il secondo client sulla VPS seguire il [profilo di livello 50](../experiments/diagnosi50/README.md).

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

Il profilo `--round-trip` autorizza una sequenza The Dust → Sanctuary → The Dust. Usa lo stesso processo BL2, una sola ricerca LAN e un solo canale SSH. Ogni trasferimento comporta una breve interruzione della connessione di gioco e una nuova ammissione. Il server ripristina la campagna e le stazioni, richiede la pulizia della mappa ancora vuota e solo dopo le verifiche riapre il traffico. Resta necessario un personaggio di prova separato di livello 51 con arma, scudo e inventario e un backup recente.

1. Nel laboratorio configurato, aggiungere al comando della campagna completata `--route-check --guest-travel --terminal-reconnect --cleanup-before-rejoin --empty-lan-check --round-trip`. A server vuoto il ritorno è automatico. Controllare `route_verified`, `lan_retained`, `same_process` e `reopened` dopo la chiusura del laboratorio.
2. Nella prova con un giocatore aggiungere invece al comando di base `--campaign-guest --play-probe --shot-origin --instant-bullets --guest-travel --terminal-reconnect --cleanup-before-rejoin --round-trip`. Usare [la procedura per il client LAN](LABORATORIO.md#client-lan-su-windows) per generare una nuova copia privata del client. Con BL2 già avviato da Steam, usare in PowerShell `& .\BL2-LAN.ps1 -Login utente@host -Reconnect -RoundTrip` e lasciare la finestra aperta. I due cambi di porta sono ammessi solo per lo stesso processo BL2 e dopo scambi di gioco nelle due direzioni.
3. Entrare una sola volta dalla lista LAN. Attendere `armed` per la tratta 1. A piedi al terminale scegliere Sanctuary una volta. Attendere il rientro automatico senza fare una seconda ricerca. Non confermare salti di missione o sovrascritture di altri personaggi.
4. A Sanctuary attendere `stable` per la tratta 1 e poi `armed` per la tratta 2 nel registro `guest_travel.jsonl`. Il ritorno resta bloccato fino a quel momento. Scegliere The Dust una sola volta e attendere la seconda riconnessione. Verificare in entrambe le mappe il livello, l'equipaggiamento e il movimento.
5. Attendere `stable` per la tratta 2 prima di uscire dal menu con il personaggio di prova. Per ciascuna tratta il controllo richiede due conferme del personaggio e almeno 75 secondi di simulazione e di tempo reale dopo la seconda conferma. Un terzo viaggio resta bloccato. Il comando `python3 -B -m reconnect_evidence --roundtrip trial-XXXXXXXX/observer` mostra gli esiti delle due tratte separatamente. Sostituire il nome della cartella con quello indicato dal laboratorio. Verificare anche `same_process`, `reconnect_traffic`, `rejoined` e `sustained` nel risultato finale.

Con `--round-trip` la prima partenza è abilitata dopo almeno 40 secondi di tempo reale e di simulazione dal rilevamento del personaggio equipaggiato a The Dust. Il server riparte da zero se durante un controllo il giocatore manca o perde i requisiti. Le richieste anticipate non vengono accodate. Il registro indica la prima lettura con `first_equipped` e la durata con `first_wait`. Prima di usare il terminale attendere comunque `armed`.

Il server richiede una pulizia a mappa vuota per tratta. L'evento `cleanup_requested` non garantisce che il motore abbia eliminato tutti gli oggetti in sospeso. Le righe `network_counts` riportano solo il numero di oggetti rilevati per classe. Un valore nullo indica che la lettura non era disponibile.

Nel profilo standard di andata e ritorno il server attende almeno 10 secondi, sia reali sia di simulazione, fra la selezione idonea del personaggio e la richiesta di avvio rapido. Se il personaggio perde i requisiti, il conteggio ricomincia alla successiva verifica positiva. In `reconnect_evidence --roundtrip`, il campo `selection_wait.verified` attesta l'attesa sui due orologi e il timer da cinque secondi.

Per lasciare concludere il conto alla rovescia di BL2 a entrambe le destinazioni aggiungere `--native-rejoin` soltanto alla prova con ospite. Il primo ingresso rimane invariato. In questa variante `selection_wait.mode` vale `native` e `verified` segnala che il laboratorio ha osservato un timer originale fra 6 e 120 secondi senza chiedere l'avvio rapido. Verificare anche `transfer_complete` in ciascuna ammissione e `sustained` per la permanenza del giocatore.

Per sperimentare un solo recupero manuale aggiungere anche `--recover-dust`. Usare lo stesso comando PowerShell di andata e ritorno. Se il ritorno automatico perde il personaggio prima della ricezione degli oggetti, attendere il menu, la chiusura del canale, il controllo dei salvataggi e la nuova indicazione `link=ready` con `recovery=true` sulla VPS. Solo a quel punto eseguire `& .\BL2-LAN.ps1 -Login utente@host` senza opzioni di viaggio e ripetere una sola ricerca LAN con il personaggio di prova. Restare a The Dust. Il risultato del recupero viene riportato a parte in `recovered_dust`. Vedi [diagnosi del ritorno a The Dust](rapporti/RITORNO-DUST.md).

Il campo `admissions` confronta i contatori di `startup.jsonl` tra ingressi consecutivi e prima dell'uscita. Mostra solo intervalli conclusi. La prima e l'ultima visita a The Dust sono separate. `applied` richiede nuove chiamate osservate per personaggio, arma e inventario durante lo stesso ingresso. Una lista vuota indica dati insufficienti o incoerenti. Questi contatori descrivono gli eventi osservati sulla VPS e non provano che il PC abbia scritto un salvataggio.

### Varianti della pulizia

La variante `--travel-purge-window` modifica soltanto nella copia temporanea l'intervallo `TimeBetweenPurgingPendingKillObjects` da 60 a 180 secondi. Usarla nei due comandi dei punti 1 e 2 insieme a `--round-trip` e `--cleanup-before-rejoin`. Omettere `--lan-ip` e `--cleanup-before-departure`. Il server verifica il valore letto dal motore e mantiene il controllo a Sanctuary. A The Dust il controllo finale richiede anche almeno 190 secondi reali e di simulazione dalla richiesta di pulizia. I timeout del gioco e del canale SSH restano invariati. La sola prova a vuoto ha un limite di esecuzione più lungo per consentire questa osservazione. L'intervallo maggiore può aumentare la memoria occupata prima della pulizia. Il laboratorio conserva il limite di 4 GiB.

Per provare la pulizia prima della partenza, aggiungere `--cleanup-before-departure` a entrambi i comandi dei punti 1 e 2, mantenendo `--cleanup-before-rejoin` e il driver originale. L'opzione è incompatibile con `--lan-ip`. Dopo una selezione valida al terminale il server richiede la pulizia e attende almeno sei secondi reali e di simulazione. Attendere senza confermare di nuovo. Il ponte continua a inoltrare i pacchetti durante questo intervallo. Il trasferimento parte solo se il giocatore, il diario e la stazione superano di nuovo i controlli. Se uno dei due orologi supera 12 secondi durante la preparazione, la prova si arresta. Il campo `source_wait` nel rapporto documenta l'attesa, senza attestare il completamento interno della pulizia.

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

Aggiungere al [comando di base della campagna completata](#campagna-completata-e-stazioni-su-the-dust) una delle varianti seguenti.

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

### Driver IP e misure dei rientri

L’opzione sperimentale `--lan-ip` è disponibile solo con `steam-travel`. Usa il driver IP di riserva già indicato dalla configurazione di UE3 ed estende la diagnostica `DevNet` nella copia temporanea. Mantiene disabilitato il registro dettagliato del traffico. Trattare tutti i registri grezzi come privati. La sonda riporta esclusivamente se i campi di errore di `PreLogin` risultano valorizzati, quando esposti dall’SDK.

Per confrontare il caricamento del personaggio con il driver IP nella campagna completata, aggiungere `--lan-ip` a entrambe le prove `--round-trip` descritte sopra. Con questo profilo, prima dell'apertura iniziale e di ogni riapertura, il laboratorio richiede un solo `IpDrv.TcpNetDriver` e zero `IpNetDriverSteamworks` visibili alla sonda. Un conteggio non disponibile interrompe la prova. Il client Windows usa lo stesso script. Per tornare al driver predefinito omettere `--lan-ip` in una nuova sessione.

Nel rapporto di `reconnect_evidence --roundtrip`, `admissions` separa i tre ingressi. I tempi facoltativi `seconds_from_prelogin` indicano quando il server ha osservato la prima chiamata di ogni metodo in quell'ingresso. `apply_to_logout` misura i secondi tra `ClientApplySaveGame` e l'inizio dell'uscita, se presenti entrambi. Queste misure non sostituiscono le verifiche di livello, arma e permanenza. Vedi [diagnosi del ritorno a The Dust](rapporti/RITORNO-DUST.md).
