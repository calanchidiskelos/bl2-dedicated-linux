# BL2 dedicato su Linux • Viaggio da The Dust a Sanctuary

**Aggiornamento del 31 dicembre 2026** · La successiva prova con pulizia anticipata e un ospite ha superato la soglia di stabilità. Vedi [risultati del viaggio singolo e del ritorno a The Dust](ANDATA-RITORNO.md). Le misure seguenti descrivono le prove precedenti.

Prova del 30 dicembre 2026 in rete privata, con un solo posto, nessun personaggio locale e nessuna GPU. Il server usa BL2 per Windows con Proton. Su Windows si usa il gioco originale e un personaggio separato di livello 51. Il mondo è una proiezione della campagna di `Save0003.sav` in Cacciatore definitivo a OP0. Il salvataggio di riferimento resta fuori dal prefisso del gioco.

## Percorsi confrontati

| Percorso verso Sanctuary | Server vuoto | Con ospite |
|---|---|---|
| Terminale nativo | La lista delle stazioni è stata verificata | Arresto di BL2 dopo la richiesta |
| Viaggio continuo assoluto via ExampleEntry | Andata e ritorno | Arresto nella mappa intermedia |
| Viaggio continuo relativo via ExampleEntry | Andata e ritorno | Arresto nella mappa intermedia |
| Viaggio continuo relativo via Loader | Andata e ritorno | Arresto nella mappa intermedia |
| Cambio con nuova connessione | Arrivo e riapertura confermati | Rientro riuscito due volte, poi disconnessione |

Per i tre viaggi continui il processo ha registrato l'errore nello stesso punto del modulo, diverso da quello del terminale nativo. Il PC ha confermato il livello 51 al rientro nel menu e tre file dei personaggi invariati dopo ciascuna delle tre prove. La sola vista degli edifici di Sanctuary senza interfaccia non basta per confermare l'arrivo.

## Prova con nuova connessione

Il server ammette un solo viaggio verso `SanctuaryAir_P`. Il percorso di prova richiede il livello 51, salvataggio e inventario caricati, scudo presente, il personaggio a piedi, nessun salvataggio o scambio in corso e la destinazione registrata. Il server sospende l'inoltro in ingresso, lascia uscire l'avviso al gioco e chiede il cambio mappa con `bUseSeamlessTravel=False`. Il canale SSH resta disponibile durante la pausa. La ripresa usa una nuova porta di origine nel laboratorio e richiede una nuova ammissione di BL2.

A vuoto BL2 ha caricato i sei livelli secondari previsti a 11,33 secondi dalla richiesta. La selezione del personaggio era pronta a 11,71 secondi. Il controllo finale è riuscito a 17,38 secondi con 287 missioni completate, nessuna attiva, 73 stazioni registrate e nessun giocatore. Questi tempi misurano il server. Le stazioni registrate includono anche stazioni di sola partenza.

La prima prova di rientro con il PC ha raggiunto Sanctuary. I due controlli del personaggio a 37,51 e 45,52 secondi dalla richiesta hanno trovato livello 51, arma e inventario. Il giocatore ha confermato di potersi muovere. Un solo collegamento SSH e una sola ricerca LAN hanno coperto entrambe le mappe.

Il gioco ha registrato poi un'uscita a 60,155 secondi di simulazione a Sanctuary, circa 44 secondi dopo il secondo ingresso. Il giocatore non aveva confermato l'uscita. Il server ha continuato a simulare la mappa, il canale SSH è rimasto aperto e si è chiuso successivamente per fine del traffico. Solo `Save0002.sav` è cambiato e al menu il personaggio era al livello 51.

## Prova prolungata

Ho dato priorità al controllo di caricamento e della selezione durante il cambio mappa. Il controllo a vuoto ha misurato una pausa di 15,35 secondi e ha riconfermato i dati del mondo dopo 85 secondi di simulazione. La verifica con ospite richiede ora almeno 75 secondi continuativi dopo la seconda conferma del personaggio. Incrocia il tempo della simulazione con quello reale, gli ingressi, le uscite e lo stato del personaggio.

Con la nuova osservazione la stessa macchina Windows ha raggiunto di nuovo Sanctuary al livello 51 e ha potuto muoversi. La sessione LAN era attiva e il gioco scambiava datagrammi. BL2 ha registrato `Destroyed` sul controller con `bReturningToMenu=False`, poi `Logout`. Sul PC è apparso «Connessione interrotta». L'ospite è tornato al menu al livello 51 e solo `Save0002.sav` è cambiato.

| Misura | Primo ingresso con rientro | Ripetizione |
|---|---:|---:|
| Riapertura dalla richiesta del terminale | 17,54 s | 15,59 s |
| Nuovo ingresso dalla richiesta | 20,41 s | 18,15 s |
| Prima conferma di arma e livello dalla richiesta | 37,51 s | 35,58 s |
| Tempo della mappa al momento dell'uscita | 60,155 s | 60,164 s |
| Durata dal secondo ingresso all'uscita sul server | 44,25 s | 46,58 s |

Le due uscite distano 9 millisecondi sul tempo della mappa. Il processo di gioco e il collegamento SSH erano ancora attivi. Le sole osservazioni non identificano la causa. Nella configurazione temporanea del gioco sia `TimeBetweenPurgingPendingKillObjects` sia `InitialConnectTimeout` del driver IP valgono 60 secondi. Nessun parametro di rete è stato cambiato.

## Verifiche successive senza PC

La variante `--cleanup-before-rejoin` richiede al gioco una sola pulizia degli oggetti rimossi dopo il ripristino della mappa vuota e prima della riapertura. La firma della [funzione di WorldInfo](https://wiki.beyondunreal.com/UE3%3AWorldInfo_native_functions_%28UDK%29) è stata verificata direttamente in BL2. La funzione ha restituito il controllo al gioco senza errori. Il tempo dall'ultima pulizia non era leggibile dal sensore. Il completamento effettivo della pulizia e l'effetto sul giocatore restano da accertare.

A server vuoto la prima prova con pulizia anticipata ha riconfermato i dati dopo 85 secondi di simulazione a Sanctuary. Nella verifica successiva con sessione LAN attiva, il controllo complessivo ha respinto il risultato perché alla partenza era disponibile una sola lettura valida dell'annuncio. Il laboratorio ora attende due letture consecutive e interrompe la prova se il tempo di attesa supera il limite.

Ripetendo la prova con `--empty-lan-check`, il server ha verificato la sessione prima della partenza, alla riapertura e a 85,03 secondi di simulazione a Sanctuary. La riapertura è avvenuta 15,48 secondi dopo la richiesta. I controlli hanno confermato un posto libero, livello di riferimento 50, modalità Cacciatore definitivo, 287 missioni completate e 73 stazioni. Il gioco ha registrato zero giocatori e nessun errore del motore. I controlli interni `route_verified`, `reopened` e `lan_retained` sono riusciti. Il processo di controllo esterno ha riportato codice 143 mentre il laboratorio era ancora in esecuzione. Il registro finale del laboratorio conferma i tre esiti e la chiusura di Steam con codice 0.

Questa verifica è avvenuta interamente sulla VPS, senza ricerca LAN esterna e senza ingresso di un PC. Resta da verificare la tenuta del collegamento con un ospite.

## Limiti e isolamento

I profili con la campagna completa bloccano per impostazione predefinita le richieste intercettate che avevano causato gli arresti. L'opzione di prova abilita unicamente il tragitto sopra descritto. Il ritorno con ospite, le altre destinazioni, le transizioni tramite uscite di zona, più giocatori e un server pubblico restano da verificare. I risultati non attestano correzioni per il garage, l'IA o i dialoghi.

La rete del laboratorio espone solo il loopback al gioco. L'accesso temporaneo usa l'SSH già esistente. Nessuna modifica alle porte pubbliche, al firewall o ai servizi dell'utente. Il client per Windows resta distinto dallo script precedente e limita il cambio di porta a un solo processo BL2. All'uscita il controllo sul PC confronta le impronte dei tre file `Save*.sav`. Non esamina profili, backup o altri dati.

## Verifiche ripetibili

Tutti i 395 test locali della suite `python3 -B -m unittest -q` sono passati. Le prove aggiuntive hanno utilizzato due porte di origine UDP successive nella rete isolata, con un messaggio inviato in pausa e scartato. Il comando `python3 -B -m reconnect_evidence` con le cinque cartelle dei registri ha distinto i tre arresti iniziali dai due rientri seguiti da disconnessione. Le prove con il gioco richiedono un ambiente già configurato, una copia propria di BL2 e un riferimento di campagna compatibile.

Il controllo del traffico si ferma se il registro del viaggio scompare, viene troncato o diventa illeggibile. La riproduzione progressiva dei due registri dei rientri ha confermato 101 letture nelle fasi di apertura, pausa e riapertura. Il generatore `prepare_lan.py` prepara una copia privata dello script Windows con il percorso corretto dell'assistente SSH. La prima copia del client di rientro conteneva il segnaposto del modello e si era fermata prima dello scambio dei pacchetti di gioco. Le due prove di rientro sono state eseguite con la copia corretta.

La prossima verifica con un giocatore dovrà controllare una sessione a Sanctuary per almeno 75 secondi dopo la seconda conferma di livello e inventario. Se il problema si ripresenta, confrontare nuovamente il tempo della mappa al momento dell'uscita e la durata del collegamento. Finché questa verifica non riesce, tenere disabilitati i viaggi con ospiti nelle sessioni ordinarie.
