# Primo ingresso LAN con campagna senza host

Il client originale Windows ha raggiunto `Glacial_P` dopo la ricerca LAN dal menu. L'ingresso è riuscito, ma il personaggio ospite **non è stato ripristinato correttamente**. Il giocatore ha segnalato di vedere nel menu un personaggio di livello 51 con equipaggiamento e in mappa un personaggio di livello 1 senza equipaggiamento e senza missioni. Nella stessa sessione il server ha superato i controlli `dedicated` e `one_peer`. L'avviso di versione che aveva interrotto i tentativi precedenti non ha impedito questo ingresso.

La [versione collaudata](https://github.com/calanchidiskelos/bl2-dedicated-linux/commit/80f81bf37bc3d997cd3f495a815cfb556c316c63) usa l'eseguibile Windows di BL2 con Steam offline e Proton su Ubuntu. Il client Windows è stato avviato normalmente da Steam, con SHiFT inizializzato prima della ricerca. Il trasporto è rimasto privato, tramite il canale SSH temporaneo che collega un solo client al loopback del laboratorio. Nessuna pubblicazione della sessione su Internet.

## Verifiche sul server

| Fase | Risultato osservato |
| --- | --- |
| Contenuti | 36 voci accettate, zero rifiutate, 21 pacchetti di compatibilità nella mappa |
| Prima dell'ingresso | Due verifiche del diario in UVHM OP 0. Nessun controller o personaggio dei giocatori presente. Un posto libero |
| Ricerca | Una richiesta LAN e una risposta inoltrata al client |
| Ingresso | `PreLogin` senza errore, `PostLogin` e `RestartPlayer`. Un'identità remota, zero giocatori locali, `NetMode = 1` |
| Dopo l'ingresso | In tutti e tre i campioni concordano modalità, stati, contatori e gruppi di obiettivi delle 16 missioni |
| Orologio | Nei campioni con un giocatore il mondo è avanzato di 183,01 s in 182,86 s reali, compreso il periodo successivo alla chiusura del canale. Questa misura non indica la latenza del client |

La preparazione ha estratto i dati della campagna dal salvataggio senza montare il file completo nel prefisso del gioco. Il server ha inizializzato il diario una volta a mondo vuoto. Le riletture successive all'ingresso non hanno riapplicato i progressi. Non è stato eseguito il Monitor del vecchio server.

## Limiti verificati

- I livelli di 15 missioni su 16 coincidevano con il salvataggio. Una missione attiva registrata a livello 51 è rimasta al 50. Il server non ha indicato una missione selezionata. Il giocatore non ha visto missioni sul PC malgrado la presenza delle 16 voci sul server.
- Dopo l'ingresso risultavano un controller e due oggetti di tipo `WillowPlayerPawn`. Il conteggio degli oggetti non identifica da solo i personaggi presenti a schermo. L'unico giocatore registrato era quello remoto.
- L'unico `WillowAIPawn` campionato ha riportato livello 0. Servono un combattimento e altri campioni per valutare la difficoltà e il livello dei nemici.
- Il collaudo copre un solo ospite e una mappa. Rimangono da provare cambi mappa, rientro, stabilità prolungata, progressi salvati e sincronizzazione delle missioni. Il prototipo non conserva i nuovi progressi del server.

Il canale si è chiuso dal lato del client. Con 5.070 datagrammi verso il gioco e 4.485 in risposta sul laboratorio, il motore indicava ancora un giocatore al termine della finestra di osservazione. Il registro non contiene un evento `Logout`. Steam è uscito con codice 0 e il socket temporaneo è stato rimosso. Il codice di uscita positivo documenta il collegamento. Non equivale al ripristino del personaggio.

## Diagnosi successiva

Una volta disconnesso, il giocatore ha rivisto il livello 51 nel menu di BL2. L'integrità dell'inventario sul PC resta da verificare. L'inizializzazione della campagna sul server e il caricamento del personaggio dell'ospite sono due verifiche distinte. I dati raccolti non stabiliscono se manchi il trasferimento del salvataggio, l'applicazione al personaggio o la comunicazione del diario.

Dopo la prova è stata aggiunta una diagnostica passiva per la modalità `--campaign-guest`. Registra il nome del primo evento osservato e il conteggio delle chiamate lato server per il trasferimento del personaggio, l'applicazione dell'inventario e lo scambio delle missioni. Non legge gli argomenti. L'assenza di una chiamata osservabile non prova che il client abbia saltato quel passaggio. La diagnostica è coperta da test locali e deve ancora essere provata in partita.

Per un nuovo collaudo usare un personaggio creato per i test con livello e inventario riconoscibili e un backup locale verificato. Escludere il profilo principale fino alla verifica di caricamento, sincronizzazione e uscita. Per ripetere la prova usare il [percorso LAN con campagna](../ORIGINI.md#primo-ingresso-su-glacial_p). Il repository contiene soltanto codice, documentazione e test. Le cartelle di esecuzione e i dati dei giocatori rimangono esclusi.
