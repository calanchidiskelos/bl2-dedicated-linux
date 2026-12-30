# Confronto dei DLC di Borderlands 2

Questa copia sperimentale deriva dalla revisione `b6b1d0f` di bl2-dedicated-linux. Il file README descrive i prerequisiti della VPS e le prove precedenti. L'archivio contiene solo sorgenti e istruzioni. Il gioco, il client Steam e l'installazione privata della fase 2B devono già esistere.

## Ripetere le misurazioni

Usare una sola prova alla volta dalla cartella dei sorgenti. I comandi qui sotto presuppongono che l'installazione privata sia nella cartella sorella `phase2b`. Il programma richiede una copia del gioco verificata e inattiva con Steam Cloud spento. Crea un prefisso Proton nuovo per ogni prova. Il gioco è montato in sola lettura. Steam offline può scrivere nella sua cache privata. Il profilo originale del gioco è escluso. Non occorrono ospiti, SSH o regole di rete.

| Prova | Comando |
| --- | --- |
| Titolo senza interazione | `python3 -B -I lab.py ../phase2b steam-menu --dlc-trace` |
| Client normale con controllo manuale del menu | `python3 -B -I lab.py ../phase2b steam-menu --dlc-trace --menu-view` |
| Dedicato, rilevamento dopo il cambio mappa | `python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --refresh-content --dlc-trace` |
| Dedicato, rilevamento nel menu prima del cambio mappa | `python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --refresh-before-travel --dlc-trace` |

La modalità dedicata usa il gestore originale e chiede una sola volta `RefreshDLC()`. La variante anticipata aspetta che il server sia vuoto e il gestore inattivo, poi attende l'esito e un intervallo di sei secondi prima di richiedere il cambio mappa. Non forza il valore di alcun campo di compatibilità.

## Controllo manuale della schermata iniziale

`--menu-view` vale solo per il menu senza ospiti. Usa Xvfb sul display privato `:71`, xdotool dalla cartella `ctrl` della fase 2B, xprop, xwd e Pillow. Nella cartella locale `trial-*/view` dell'avvio corrente, scrivere nel file `next` un solo comando per volta. Con `snap` il laboratorio verifica titolo e classe della finestra BL2 in primo piano e salva la cattura numerata. Verificare sempre la cattura prima del singolo comando `enter` o `escape`. I tasti sono limitati alla stessa finestra dopo la cattura. Nella prova si è usato il controllo manuale solo per il titolo e per i messaggi informativi, senza modifiche all'account. Il file vuoto `finish` nella stessa cartella conclude il campionamento dopo almeno 130 secondi dall'avvio. Il limite automatico per la finestra di osservazione manuale è 285 secondi.

## Come leggere i risultati

Il laboratorio scrive le osservazioni locali in `trial-*/observer`. Conservare queste cartelle in privato. Ogni avvio usa una propria origine dei tempi.

- `world.jsonl` distingue il client locale con NetMode 0 dal dedicato con NetMode 1 e zero giocatori locali.
- `dlc.jsonl` riporta tempi, conteggi, categorie e motivi esposti dal gestore. La sonda legge gli oggetti effettivi dell'engine. Gli elenchi dettagliati si trovano nei campioni in cui cambiano i conteggi. Un valore mancante indica che la proprietà non era osservabile. Non va interpretato come zero.
- `lan.jsonl` è prodotto solo dalla sonda per la sessione dedicata. L'apertura della sessione LAN non attesta la compatibilità dei contenuti.
- `menu_observed` indica la presenza del mondo locale del menu. Da solo non dimostra l'avvio di FindDLC o il completamento della schermata del titolo. Per la prova normale verificare il passaggio oltre il titolo e l'elenco dei contenuti accettati nel tempo.

I test senza Steam si eseguono con `python3 -B -m unittest -q`. Le sessioni reali hanno un limite di 2 vCPU e 4 GiB, senza swap per il gruppo. Sono misure di inizializzazione, non di giocabilità.
