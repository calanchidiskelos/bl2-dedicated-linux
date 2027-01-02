# Diagnosi del dedicato Windows

Per avviare il server seguire la [guida Windows](README.md). Per entrare con il gioco sul PC seguire la [procedura LAN](COMMUNITY.md). Queste note distinguono i controlli già riusciti su Windows dagli esperimenti da ripetere.

## Controlli verificati su Windows

### Errore di patch o DLC

Se compare `dlgDlcCompatMismatch`, controllare prima la build del gioco e poi la sequenza in `dlc.jsonl`. Due installazioni identiche possono avere contenuti diversi caricati in memoria.

1. In `MenuMap`, con il mondo vuoto e il gestore inattivo, verificare una sola chiamata a `engine.DLCManager.RefreshDLC(True, False)`. La chiamata senza argomenti non inizializzava la compatibilità nelle prove precedenti.
2. Attendere la fine dell’enumerazione e altri sei secondi prima di `ServerTravel`. Se manca la notifica di completamento, [check_dlc.py](check_dlc.py) usa un campione stabile del gestore. Non misurare l’attesa dal solo ritorno della chiamata.
3. Nella mappa finale verificare 36 contenuti installati, zero respinti, 21 `ContentPackages`, 21 `NamedDLCCompatibilityBundles`, `HasCompatibilityData() = True` e `NeedsCompatibilityPack() = False`. I conteggi descrivono l’installazione collaudata. Lasciare al gioco i controlli di licenza e compatibilità.

### Partita visibile, ingresso fallito

Su Caustic Caverns la porta di ricerca è rimasta aperta per circa due secondi. Il client controlla subito che appartenga al gioco. Il ponte ascolta anche la risposta in broadcast sulla 14001. Il client traduce l’indirizzo della VM presente nell’annuncio verso il proprio indirizzo di loopback.

Controllare separatamente richiesta, risposta e datagrammi di gioco nelle due direzioni. Sulla stessa macchina una risposta diretta della VM può far comparire la partita anche se il ponte ha ricevuto zero risposte. Per confermare l’ingresso cercare anche `PostLogin` nel registro del dedicato.

### Personaggio di livello 1

I valori `game_state` e `gri_state` in `join.jsonl` descrivono la fase del gioco. Il numero di posti liberi si legge separatamente in `status.json`.

| Osservazione | Controllo successivo |
|---|---|
| 0/0 a mondo vuoto | Attendere che la selezione raggiunga 2/2 prima di collegarsi. |
| 2/2 al primo `PostLogin` | Verificare `ClientApplySaveGame`, livello previsto, `ApplyInventorySaveGameData`, arma e scudo sul PC. Su Caustic Caverns l’inventario è arrivato dopo circa 154 secondi. |
| 4/4 dopo l’ultimo `Logout` | Il rientro ha saltato il trasferimento. Attendere due letture aggiornate senza giocatori né identità, riavviare solo il dedicato vuoto e ricontrollare 2/2. |

Con `loaded=true` e `save_level=0` il personaggio può ancora apparire al livello 1. Non salvare sopra il riferimento. Non forzare il livello, lo stato della selezione o l’inventario.

### Spari senza impatto visibile

Su `caverns4` la sonda passiva ha registrato cinque `WeaponFired` e quindici `AddProj` per cinque munizioni consumate. Non ha rilevato indici validi del gestore. Il risultato lascia aperta la verifica di volo, impatto e danno. Confrontare `community_play.json` con quanto vede il giocatore, usando un solo ospite e la stessa arma prima e dopo uno spostamento laterale.

## Esperimenti storici da ripetere su Windows

Le seguenti misure provengono da prove precedenti su The Dust. Il profilo `round50` prepara strumenti sperimentali. Le modifiche al tiro descritte qui non sono attive nella prova LAN su `caverns4`.

| Prova | Risultato storico e limite |
|---|---|
| Origine dei razzi | In cinque tiri l’origine corretta coincideva con l’inizio della mira. Confrontare `native_trace_gap` e `spawn_trace_gap` per lo stesso tiro. La correzione da sola lasciava irrisolto il problema dei proiettili leggeri. |
| Proiettili leggeri | In 235 tiri convertiti al percorso istantaneo, il giocatore ha confermato impatti e danno. La conversione elimina il tempo di volo e può alterare gli effetti delle armi. Il volo nativo resta da verificare. |
| Granate | Separare i lanci dalle raffiche. Confrontare salute e scudo prima e dopo il danno ad area. Sommare anche gli eventi di danno annidati conterebbe due volte lo stesso effetto. |
| Viaggio e rientro | Un ritorno a The Dust si è interrotto dopo `ClientApplySaveGame`, prima di ricevere gli oggetti. Verificare ogni ingresso dall’inizio fino all’inventario e alla stabilità del giocatore. Mantenere i viaggi bloccati nella prova a mappa fissa. |

Per le missioni confrontare lo stato del diario, il gruppo di obiettivi e l’ordine di inizializzazione degli eventi della mappa. Le 287 definizioni e le 73 stazioni del riferimento non garantiscono l’apertura di una porta, l’avanzamento della missione o l’attivazione dei dialoghi. Verificare queste azioni dal PC, senza forzarle.
