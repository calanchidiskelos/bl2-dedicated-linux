# Prove su Interlude con il personaggio di livello 51

[Stato del progetto](../README.md) · [Rapporti](rapporti/README.md)

Le prove storiche in questa pagina utilizzano una campagna con missioni ancora attive. I comandi per il [mondo completato](VIAGGI.md) prevedono un riferimento diverso.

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

[Risultati e limiti del confronto su Interlude](rapporti/CONFRONTO-MONDO.md)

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

Su `Interlude_P` usare una sola copia di prova di livello 51 sul PC, con backup verificato. Il comando usa il [laboratorio privato](LABORATORIO.md). `SAVE` contiene il percorso assoluto del riferimento dell’host.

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

I comandi richiedono [l’ambiente privato](LABORATORIO.md), il percorso assoluto del riferimento in `SAVE`, un backup verificato e un personaggio di prova separato sul PC. Si eseguono uno per volta.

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
