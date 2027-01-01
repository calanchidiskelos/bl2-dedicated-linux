# Spark e lobby private sul dedicato Windows

**Stato del collaudo del 1° gennaio 2027** — The Dust funziona in LAN. La richiesta di inizializzazione di Spark parte con zero giocatori locali. La prova online si ferma prima della conferma di inizializzazione. Ingresso da GeForce NOW e proiettili visibili dall’ospite restano da verificare.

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

La sonda del menu registra i ritorni visibili allo SDK di \`StartProcess\`, \`PerformStep\`, \`CheckForTMS\`, \`HttpInit\`, \`CompleteInitialization\` e \`TriggerSparkInitializedDelegates\`. Si installa prima del primo campione del menu, senza invocare questi metodi. Per ogni metodo conserva la prima osservazione e i cambiamenti del codice di ritorno. Il codice 0 è distinto da un valore sconosciuto. Queste letture aggiuntive sono state verificate su dati sintetici. Il confronto grafico iniziale è precedente alla loro introduzione.

Nel prossimo confronto controllare gli hook installati nella riga \`api\` con ruolo \`spark_steps\`, poi la sequenza \`events\` del riepilogo. Confrontare il primo ritorno di \`StartProcess\` con \`CurrentStep\`, \`IsInitializing\`, \`IsInitialized\` e \`IsTmsComplete\` in \`menu_periods\`. La lettura dello stato può perdere fasi brevi tra due campioni. Un evento assente non equivale a un ritorno negativo.

## Uso in laboratorio

Le prove richiedono la [preparazione del profilo vuoto su Windows](README.md) e una copia di laboratorio già verificata. I percorsi di esempio dei file di input, l’utente di test e la topologia di rete sono vincoli della VM usata per lo sviluppo. I due MAC assegnati e le reti private in `run_private.py` sono parametri del laboratorio. Il programma si ferma in un ambiente diverso. Lo script non configura Hyper-V, le regole del firewall o il NAT. L’operatore controlla separatamente che non esistano inoltri pubblici.

* `lobby_client.py` e `lobby_probe.py` osservano il menu originale in una copia separata. Il menu può aprire automaticamente una lobby per amici prima della scelta della modalità. Per analizzare un registro locale del menu usare `python experiments/windows/lobby_compare.py percorso/al/registro.jsonl`.
* `run_private.py` richiede `--control-dir` con una nuova cartella di controllo del laboratorio. In assenza di una modalità attiva osserva il dedicato. `--inspect-offline` raccoglie le dichiarazioni dei metodi nella VM isolata.
* `--spark-only` tenta una sola inizializzazione a mondo pronto. `--spark-menu` anticipa la richiesta in MenuMap dopo il controllo dei DLC. Entrambe escludono la creazione di sessioni e l’invio di inviti.
* `--spark-private` può richiedere la creazione solo dopo due letture positive consecutive e un ulteriore controllo. Richiede login, Spark attivo, processo abilitato, inizializzazione e TMS completati, server vuoto e controlli della campagna superati. Rifiuta le opzioni di invito e avvio. Il vecchio `--create-private` è una modalità di confronto separata che non verifica Spark.
* `spark_path.py` verifica la firma esposta dal gioco e usa l’indice 0 solo dopo il login nativo. I tre parametri di notifica del chiamante restano scollegati. Il codice non crea giocatori locali, non invia notifiche di successo e non modifica compatibilità o diritti sui DLC.

Le prove richiedono Steam Cloud di BL2 disattivato e nessuno slot personaggio nella VM. I controlli dell’indice e del profilo online richiedono impronte locali verificate separatamente per riusare i dati di prova. Tenere privati impronte, registri grezzi, contenuti della cartella di controllo e file di gioco. Le modalità di prova sono limitate a 15 minuti per processo, con arresto tramite il file `STOP` nella cartella di controllo.

## Verifica senza gioco

Dalla radice del ramo Windows, con Python 3.12 e Git disponibili, eseguire i test sintetici e quelli portabili.

```powershell
python -B -X utf8 -m unittest discover -s experiments/windows -p 'test_*.py' -q
python -I -B -X utf8 experiments/windows/portable_tests.py
```

I test verificano la logica della sonda e le condizioni per autorizzare la prova. Per dichiarare riuscita una partita online servono un ospite effettivamente collegato e l’ingresso nel mondo. Per i proiettili va confrontato lo sparo osservato sul client con gli eventi del dedicato.
