# BL2 dedicato su Ubuntu · DLC e campagna senza host

## Pacchetti di compatibilità

La funzione esposta dal motore è `Engine.DownloadableContentManager:RefreshDLC`. I due parametri booleani facoltativi sono `InCanInstallCompatibilityContent` e `InCanEnumerateMarketplaceContent`. Sul dedicato si può chiamare `engine.DLCManager.RefreshDLC(True, False)` in MenuMap, una volta, con il gestore inattivo e il server ancora vuoto. Il primo parametro chiede al gioco di caricare la compatibilità. Il secondo lascia fuori il catalogo online. Il motore conserva le sue verifiche. La prova non scarica pacchetti e non modifica file di gioco o licenze.

| Misura | Menu normale | Dedicato senza argomenti | Dedicato con i due argomenti | Con gli stessi argomenti e una copia del salvataggio |
| --- | ---: | ---: | ---: | ---: |
| Giocatori locali | 1 | 0 | 0 | 0 |
| Compatibilità accettate | 21 | 0 | 21 | 21 |
| Contenuti associati accettati | 13 | 0 | 13 | 13 |
| Altri contenuti accettati | 2 | 2 | 2 | 2 |
| Totale accettato | 36 | 2 | 36 | 36 |
| Totale rifiutato | 0 | 34 | 0 | 0 |
| Pacchetti in `ContentPackages` in Glacial_P | — | 0 | 21 | 21 |

Le 36 voci del gestore corrispondono per cartella e categoria a quelle osservate nel menu normale. Il CSV riporta il confronto. Sono voci tecniche, alcune appartenenti allo stesso prodotto.

La chiamata restituisce `True`. In seguito il motore esegue `FindDLC`, `RefreshDLCComplete`, `InstallAllDLC` e `InstallDLCs`. Durante la ricerca, `bCanInstallCompatibilityContent` passa a vero. Dopo il cambio mappa torna a falso, con `bCouldInstallCompatibilityContent` vero e i contenuti ancora installati. La verifica nella mappa con il salvataggio rileva `HasCompatibilityData() = True`, `NeedsCompatibilityPack() = False` e nessuna enumerazione pendente.

## Campagna del salvataggio

La copia del file fornito e l'ultimo backup del vecchio profilo differiscono come file. Coincidono livello, modalità, OP, missione selezionata e conteggio degli stati per ciascun diario. È stato usato il file fornito dall'utente, verificato con i controlli di integrità WSG del progetto. Il lettore locale distingue i dati della campagna dai dati personali del personaggio seguendo lo [schema WillowTwoSave](https://github.com/gibbed/Gibbed.Borderlands2/tree/e7afdaf45265024725d55d9d19dfee5ce077ff2b/projects/Gibbed.Borderlands2.ProtoBufFormats/WillowTwoSave) e le [estensioni del formato](https://github.com/gibbed/Gibbed.Borderlands2/blob/e7afdaf45265024725d55d9d19dfee5ce077ff2b/projects/Gibbed.Borderlands2.FileFormats/SaveExpansion.cs#L118-L205).

- Personaggio di livello 50, Cacciatore definitivo (UVHM), OP 0.
- Nel terzo diario ci sono 14 missioni completate e 2 attive. Le due attive riportano livelli propri 50 e 51. È selezionata «Troppo vicino per i missili».
- L'ultima stazione registrata è `Interlude`. La prova resta in `Glacial_P` per confrontare sempre la stessa mappa.
- Aggiungendo solo il file al profilo temporaneo prima dell'avvio, il mondo rimane in modalità Normale, senza missione selezionata. Il gestore dei salvataggi esiste. Il registro contiene 287 definizioni e nessun giocatore locale. Il numero di definizioni non indica il numero di missioni avviate.

## Ripristino del mondo senza personaggio

In due avvii indipendenti il laboratorio ha letto la campagna del file, risolto le definizioni delle 16 missioni e passato i dati alle funzioni del gioco. `WillowGameReplicationInfo.SetCurrentPlaythrough(None, 2)` ha portato il mondo in UVHM. `MissionTracker.InitializeWorldMissionState` ha accettato il diario con controller assente. Sono esclusi inventario, ricompense in sospeso, equipaggiamento e valuta. Le [note tecniche sul caricamento](https://github.com/zuhuHix/BL2_ReBased/blob/0d00383865c94741b9b21acfce22496f85412076/docs/verification/NATIVE_SAVE_LOAD.md#L179-L258) hanno aiutato a identificare la corrispondenza fra i campi del salvataggio e le strutture del gioco.

Nell'ultima prova l'annuncio LAN è stato richiesto solo dopo la prima rilettura corretta del diario. Il controllo è stato ripetuto circa 12 secondi dopo, a sessione attiva.

| Verifica in `Glacial_P` | Esito |
| --- | --- |
| Modalità, livello OP | Cacciatore definitivo, OP 0 |
| Stato delle missioni | 16 su 16 corrispondenti |
| Contatori e gruppi di obiettivi | 16 su 16 corrispondenti per entrambi i controlli |
| Livello delle missioni | 15 su 16 corrispondenti. «Troppo vicino per i missili» è attiva a livello 50, nel file è 51 |
| Missione selezionata | Nessuna. Il tentativo con `SetActiveMission` senza giocatore non ha ripristinato il tracciamento, con entrambi i valori di `bFromActivation` |
| Giocatori sul server | Zero controller, zero personaggi dei giocatori, 0 su 1 posti occupati |
| Livello dei nemici | Da verificare. L'unico oggetto `WillowAIPawn` osservato a mappa vuota ha restituito 0. Il campione non identifica un nemico in combattimento |

Queste misure dimostrano che si può avviare parte della campagna da una copia del salvataggio, con il mondo vuoto. Mancano ancora la verifica della replicazione verso l'ospite, la ripresa della missione sul suo schermo, l'avanzamento delle missioni, la persistenza e l'eventuale ripristino degli eventi della mappa.

## Interpretazione del livello

Il salvataggio contiene un livello del personaggio, una modalità della campagna e un livello per singola missione. Il prototipo legge il livello 50 come riferimento, imposta la modalità e passa i livelli delle missioni al motore. Non crea un personaggio di livello 50 e non impone un livello globale ai nemici. `GameDifficulty = 1.0` rimane uguale anche quando `CurrentPlaythrough` passa da 0 a 2.

Nella [descrizione della modalità Cacciatore definitivo su Steam](https://store.steampowered.com/news/posts/?appids=8870%2C200510%2C49520%2C216690%2C82073%2C207870%2C213230%2C82000%2C8930%2C7670%2C3900%2C5030&enddate=1365197270) il livello dei nemici e dei boss in cooperativa dipende dal giocatore di livello più alto. Con livelli 51, 51 e 55 il riferimento è 55. I due personaggi di livello 51 restano tali. Il livello individuale di un nemico può differire dal riferimento. Il file dell'host conserva il diario e la modalità della campagna. Il laboratorio non inserisce il livello 50 dell'host fra i giocatori. L'effetto sul server dedicato andrà misurato con il primo ospite, rileggendo modalità e diario dopo l'ingresso, osservando i nemici generati e verificando un cambio mappa.

## Ambiente e ripetibilità

Ubuntu x86_64, Steam offline, build Windows 9218157, Proton, UnrealSDK. Rete privata con solo loopback, nessuna GPU e nessun canale esterno. Limiti di 2 vCPU e 4 GiB con priorità ridotta. Il gioco è montato in sola lettura. Steam mantiene la cache privata e ogni prova crea un nuovo prefisso Proton. Steam Cloud resta disabilitato. La sessione LAN di prova è limitata a un posto.

I sorgenti sono una variante locale. I comandi presuppongono la struttura privata già predisposta sulla VPS. Le opzioni del salvataggio sono incompatibili con `--guest`. La prova non avvia il Monitor o il precedente server Windows.

```bash
python3 -B -m unittest -q
python3 -B -I lab.py ../phase2b steam-travel --map Glacial_P --discover --dlc-trace --refresh-before-travel --init-compatibility
```

Per ripetere il confronto con la sola copia, aggiungere `--reference-save` seguito dal percorso del proprio `Save0001.sav`. Per l'applicazione sperimentale aggiungere anche `--world-seed`. Il lettore usa i controlli WSG e il modulo LZO del progetto BL2 Mod Server 0.10.15. Il prototipo accetta il formato del diario collaudato, limitato a UVHM OP 0, missioni base compatibili e senza ricompense da assegnare. Profili diversi possono essere rifiutati. Le cartelle private `trial-*` contengono prefissi e dati di prova e sono escluse dall'archivio.

La voce `journal_matches` in `observer/startup.jsonl` verifica modalità, stato, contatori e gruppi di obiettivi. I livelli delle missioni e la selezione a schermo sono controlli separati. La prova non riscrive il salvataggio e non conserva eventuali nuovi progressi. Non è stato eseguito alcun nuovo collegamento del PC Windows. L'ingresso effettivo richiede una verifica separata di `PostLogin` con il client originale.
