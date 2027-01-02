# Borderlands 2 su Windows · Caustic Caverns e The Dust

**Caustic Caverns** · Un ospite al livello 50 è entrato tramite il ponte LAN dopo l’avvio del dedicato vuoto, senza personaggio dell’host. Il rientro nello stesso processo dopo l’uscita dell’ultimo ospite ha invece prodotto un personaggio di livello 1. Leggere la [procedura di selezione e riavvio a vuoto](COMMUNITY.md#primo-ingresso-e-rientro). La prova online si è fermata prima della pubblicazione su SHiFT. [Risultati delle chiamate native di login](SPARK.md#verifica-del-login-dedicato-a-caustic-caverns).

**Server della comunità** · Il [ponte per la modalità LAN](COMMUNITY.md) collega il dedicato a un programma PowerShell sul PC di ogni ospite. Il prototipo gestisce quattro canali e misura i posti liberi direttamente nel gioco. L’accesso da Internet resta da collaudare.

**Prove online** — La [diagnostica Spark e SHiFT](SPARK.md) documenta il confronto con una lobby a inviti. Il dedicato arriva a The Dust senza giocatore locale. L’ingresso da GeForce NOW e la visibilità dei proiettili in quella sessione restano da verificare.

Questa guida riguarda il ramo [`windows-native`](https://github.com/calanchidiskelos/bl2-dedicated-linux/tree/windows-native). Per Ubuntu con Steam e Proton consultare il [laboratorio Linux su `main`](https://github.com/calanchidiskelos/bl2-dedicated-linux/blob/main/docs/LABORATORIO.md).

**Due ingressi riusciti con un ospite.** Il profilo `empty` ha avviato The Dust (`Interlude_P`) senza personaggi locali, con un posto libero e selezione 2/2. Un secondo client Steam ha trovato la partita in LAN ed è entrato con Gaige di livello 50. Dopo il riavvio del dedicato abbiamo ripetuto l’ingresso con la stessa copia del personaggio. In entrambi i casi il server ha registrato `PreLogin` e `PostLogin`, poi è tornato a 0/1 giocatori dopo `Logout`.

| Durata misurata da `PostLogin` | Prima prova | Seconda prova |
|---|---:|---:|
| Inizio del caricamento del personaggio, `ClientApplySaveGame` | 122,3 s | 121,9 s |
| Applicazione dell’inventario, `ApplyInventorySaveGameData` | 172,3 s | 169,8 s |

Questi tempi sono osservazioni su due avvii. Per confermare l’ingresso completo attendere `equipment_loaded=true` e controllare il personaggio a schermo.

| Profilo | Preparazione locale | Avvio |
| --- | --- | --- |
| `empty` | Campagna completa, passaggio da Loader, controllo della selezione e annuncio LAN | Avvio a vuoto, poi ingresso di un ospite nella sessione sorvegliata con rete di prova dedicata |
| `round50` | Aggiunge diagnostica del trasferimento, prova di tiro, IA, dialoghi e recupero | Sola preparazione. Il viaggio a Sanctuary e il ritorno su Windows restano da collaudare |

## Caustic Caverns a mappa fissa

`caverns` usa un posto, `caverns4` verifica la capacità a vuoto con quattro posti.
Il mondo di gioco è `Caverns_P`. MenuMap e Loader servono all’avvio. Il diario di
riferimento resta invariato, comprese le 73 stazioni. Una destinazione visibile
nel terminale può essere bloccata dal server.

Prima dell’annuncio [FixedTravel](fixed_travel.py) risolve e controlla i sei
metodi per le richieste ai terminali e il cambio di mappa, inclusi gli override
caricati. Registra i blocchi PRE solo sul dedicato vuoto nella mappa finale.
In caso di errore il sensore non procede con l’annuncio. Il ritorno al menu
personale non viene intercettato. Manca una prova con un giocatore reale al
terminale e alle uscite di zona.

Per la VM isolata, dopo la preparazione del profilo `empty` descritta sotto,
usare una cartella di controllo nuova sotto LOCALAPPDATA a ogni avvio.

```powershell
$control = Join-Path $env:LOCALAPPDATA ("BL2-Caverns-" + [guid]::NewGuid().ToString("N"))
python -I -B -X utf8 experiments/windows/lab_windows.py @inputs --profile caverns4
python -I -B -X utf8 experiments/windows/run_empty.py run-in-disconnected-vm @inputs --serve --reuse-trial --private-adapter --control-dir $control --caverns --capacity 4
```

Per un solo posto usare `--profile caverns` e `--capacity 1`. I comandi di avvio
verificano e sostituiscono temporaneamente il sensore e, per quattro posti, le
opzioni di capacità dell’INI della copia di laboratorio. Un arresto controllato
ripristina gli originali. Il lettore DLC richiede `--caverns` per entrambi.

La modalità `--spark-only --caverns-preflight` di `run_private.py` verifica il
mondo con limite 4 e i prerequisiti SHiFT con Steam online. Esclude la creazione
della partita, gli inviti e la pubblicazione. Le opzioni di rete dichiarano zero
posti pubblici in questa prova. Il matchmaking ufficiale richiede ancora
l’inizializzazione nativa di Spark.

Nel collaudo con Steam online il mondo è stato convalidato, con accesso Steam
attivo e limite 4. `StartProcess` ha restituito `false`. Spark è rimasto al
passo 0 con TMS incompleto. Nessuno dei 38 campioni ha confermato i prerequisiti
e il tentativo è scaduto dopo 120 secondi. [Confronto con il menu](SPARK.md).

Nella prova LAN isolata i sette strati richiesti sono risultati visibili,
il diario ha mantenuto le 287 missioni e tutti i controlli DLC sono passati.
Il gioco ha registrato i sei blocchi, compreso `Engine.GameInfo:DoTravelTheWorld`.
A 65,7 e 71,7 secondi la sessione era attiva con `bIsLanMatch=1`,
`NumPublicConnections=4`, `NumOpenPublicConnections=4` e
`NumPrivateConnections=0`. La misura riguarda la disponibilità a vuoto.
Il profilo LAN `caverns4` aggiorna il conteggio complessivo dei giocatori.
La diagnosi dettagliata dell’inventario e dell’uscita segue un solo ospite.
Restano da verificare gli ingressi simultanei e la permanenza degli altri
giocatori dopo una disconnessione.

## 1. Verifica senza gioco

Usare Python 3.12 a 64 bit e Git for Windows disponibile nel `PATH`. Eseguire i comandi PowerShell dalla radice del progetto. `python` indica l'interprete 3.12. I test usano dati sintetici, una copia temporanea dei sorgenti e connessioni locali di prova. Il test TLS con certificato temporaneo viene saltato se manca il pacchetto facoltativo `cryptography`. Non occorrono Steam, il gioco, il salvataggio, GNU patch o WSL.

```powershell
python -B -X utf8 -m unittest discover -s experiments/windows -p 'test_*.py' -q
python -I -B -X utf8 experiments/windows/portable_tests.py
python -I -B -X utf8 experiments/windows/run_empty.py check-host
```

I primi due comandi hanno superato **208 test Windows e 479 test portabili** del laboratorio `diagnosi50`. La selezione portabile comprende 479 test su 492. Le 13 esclusioni esplicite in [portable_tests.py](portable_tests.py) riguardano gli identificativi Unix, gli spazi dei nomi Linux, le convenzioni POSIX e i collegamenti simbolici. Le eccezioni non modificano i test originali.

`check-host` usa Windows PowerShell e `Get-NetUDPEndpoint` in sola lettura. Il codice 2 segnala condizioni incompatibili con la prova, frequenti su un desktop normale. Il codice 1 segnala un errore, ad esempio un controllo di sistema non accessibile. Lo stato di Steam Cloud viene controllato separatamente solo quando si richiede la prova. Un esito favorevole di `check-host` non garantisce l'isolamento futuro.

## 2. Preparazione offline con il proprio salvataggio

Servono l'installazione Steam originale di BL2 (app 49520, build 9218157), una copia privata del riferimento e il file `willow2-sdk.zip` della [versione ufficiale 3.8](https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8). Tenere lo ZIP integro e separato dalla cartella del gioco. Il laboratorio verifica la sua impronta SHA-256 e legge esclusivamente i dieci file già previsti da `platform_lab.py`.

Adattare i tre percorsi locali. Usare il riferimento completo di livello 50. Il nome di uno slot nella propria cartella Steam non è sufficiente a identificarlo.

```powershell
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2'
$save = 'C:\Lab\input\Save0003.sav'
$sdk  = 'C:\Lab\input\willow2-sdk.zip'
$inputs = @('--game', $game, '--save', $save, '--sdk', $sdk)
python -I -B -X utf8 experiments/windows/lab_windows.py @inputs --profile empty
python -I -B -X utf8 experiments/windows/lab_windows.py @inputs --profile round50
```

L'esito positivo conferma la build e l'impronta dell'eseguibile, le tre mappe, l'integrità del salvataggio e la compilazione dello script. La proiezione richiede UVHM OP0, 287 missioni completate senza missione attiva, 73 stazioni distinte tra cui Interlude e Sanctuary, ultima stazione Sanctuary. L'inventario e le ricompense personali restano esclusi. `missing_system_x86` elenca eventuali librerie mancanti nella cartella di sistema. `launched` resta sempre falso durante la preparazione.

Per salvare una copia privata aggiungere `--stage C:\Lab\prova-01` al comando di preparazione, con cartella padre esistente e destinazione nuova su disco locale. Vengono prodotti `plan.json` e la cartella `overlay`. Tenere questi file fuori da Git e dalle cartelle sincronizzate. Lo script `sdk_mods/__main__.py` contiene dati della campagna. Non sovrapporre manualmente l'overlay all'installazione Steam. L'avvio a vuoto rigenera i file dai tre input verificati.

## 3. Avvio del server a vuoto

**Usare una VM Windows di prova con console indipendente e isolamento dall’host, dagli altri dispositivi e da Internet durante l’avvio a vuoto.** La prova ordinaria richiede di scollegare la scheda della VM dall’hypervisor. Non scollegare la rete di una VPS amministrata via desktop remoto. Il programma legge lo stato della rete a intervalli e non modifica il firewall. La modalità LAN del gioco da sola non limita le interfacce di ascolto. Per l’ingresso di un ospite vedere la sezione 4.

Preparare una VM di prova con spazio per una seconda copia completa del gioco, un punto di ripristino, un utente Windows standard, Documenti locali senza dati BL2, [Visual C++ v14 x86](https://learn.microsoft.com/it-it/cpp/windows/latest-supported-vc-redist?view=msvc-170) e una sessione di test Steam già autorizzata personalmente e in modalità offline. Prima della disconnessione verificare che Cloud sia disattivato per BL2.

Il controllo ammette un solo profilo Steam e nessun salvataggio in cache. Se esiste `userdata/<profilo>/49520`, il solo file ammesso è `remotecache.vdf` con intestazione riconosciuta. Può contenere i 14 riferimenti a zero byte verificati per questo laboratorio soltanto se corrispondono allo stesso account e riportano tempi locali e remoti nulli, stati e campi previsti. Una voce diversa, un file aggiuntivo o una cartella remota bloccano la prova. Il controllo richiede sempre `cloudenabled=0` e lascia intatto l'indice.

Soltanto nella VM scollegata, dopo avere ripetuto i controlli e definito `$inputs` come sopra, il comando esplicito è

```powershell
python -I -B -X utf8 experiments/windows/run_empty.py run-in-disconnected-vm @inputs
```

Il programma controlla nuovamente lo stato dopo la copia privata in `%LOCALAPPDATA%\bl2-empty-*`. Avvia unicamente il profilo `empty`. Assegna le porte UDP osservate al PID di BL2, azzera le durate dopo un'interruzione del campionamento e valuta i registri del motore e della sonda. Il processo di prova viene terminato al primo esito positivo, in caso di errore o alla scadenza di circa 205 secondi. Steam rimane aperto. La copia e i registri restano nella VM. Ripristinare lo snapshot prima di ripetere la prova.

Il codice 0 dell'avvio richiede `ready=true`. Il codice 3 indica prova bloccata o evidenza insufficiente. La verifica incrocia almeno dieci secondi di osservazione della porta di gioco, tre secondi del servizio LAN, avanzamento dell'orologio di gioco, assenza di ospiti e personaggi locali, mappa, caricamento della campagna, diario, stazioni, annuncio di livello 50 in modalità 2 e selezione 2/2. Se Steam riavvia BL2 in un processo diverso la prova fallisce.

### Mantenere il server acceso dopo la verifica

Nella stessa VM scollegata, per lasciare il processo attivo al superamento della prova, usare al posto della prova limitata

```powershell
$control = Join-Path $env:LOCALAPPDATA ('BL2-TheDust-' + [guid]::NewGuid().ToString('N').Substring(0,10))
python -I -B -X utf8 experiments/windows/run_empty.py run-in-disconnected-vm @inputs --serve --control-dir $control
```

Il supervisore scrive `status.json` nella nuova cartella. Solo `phase=serving` con `ready=true` e aggiornamenti recenti di `checked_at` conferma che il controllo iniziale è superato e che il supervisore sta osservando il processo. La perdita di isolamento, Steam, porte o protezioni del profilo interrompe la prova. Per richiedere l'arresto, creare un file vuoto di nome `STOP` nella cartella di controllo di questa esecuzione. Attendere lo stato `stopped`. Tenere la VM scollegata anche dopo l'arresto.

### Riavvio sul desktop di BL2Test

Nel primo tentativo il server ha aperto il menu principale. Per l’avvio dedicato su Windows si chiama direttamente `Borderlands2.exe` e gli argomenti devono iniziare con `server Interlude_P`. Le opzioni del client descritte nella sezione 4 sono separate.

La configurazione locale di BL2Test usa `--reuse-trial` insieme a `--serve` e a una nuova cartella di controllo a ogni avvio. Il riuso è specifico della copia privata generata nella prima prova. I controlli richiedono un solo profilo Steam con Cloud disattivato, i 13 riferimenti a salvataggi e backup a zero byte, il profilo temporaneo di 357 byte corrispondente all'indice di Steam senza data remota e nessun personaggio locale. Prima dell'avvio si verificano l'eseguibile e i file generati. I soli registri di diagnosi precedenti vengono spostati in `previous` nella nuova cartella di controllo.

Nel laboratorio locale i comandi sul desktop di BL2Test consentono di avviare, controllare e fermare la sessione. Questi collegamenti sono specifici della VM. L’utente deve essere già entrato in Windows e avere aperto Steam in modalità offline. Conservare i dati di prova nella VM e mantenere l’isolamento anche dopo lo spegnimento del server. Se i controlli si bloccano, esaminare il rapporto locale senza modificare i file di Steam.

### Scheda di collaudo senza accesso di rete

Con la sola interfaccia di loopback il motore ha raggiunto The Dust e aperto UDP 7777, ma Steamworks ha rifiutato la richiesta LAN. Per ottenere l’annuncio è stata usata una scheda Hyper-V isolata. L’opzione `--private-adapter` richiede anche `--serve --reuse-trial` ed è specifica del laboratorio BL2Test.

- Hyper-V deve avere uno [switch privato](https://learn.microsoft.com/en-us/powershell/module/hyper-v/new-vmswitch?view=windowsserver2025-ps) con la sola VM di prova, senza accesso dalla gestione e senza NAT. Sulla scheda della VM devono essere attive le [regole di blocco](https://learn.microsoft.com/en-us/powershell/module/hyper-v/add-vmnetworkadapteracl?view=windowsserver2025-ps) per tutti i MAC e per tutti gli indirizzi IPv4 e IPv6, sia in entrata sia in uscita.
- Il controllo all’interno di Windows richiede la sola scheda di prova oltre al loopback, un indirizzo fisso di laboratorio `192.0.2.50/30`, il MAC previsto, nessun gateway e solo eventuali IPv6 locali al collegamento. Il supervisore ricontrolla questi dati a ogni campione. Lo switch e le regole Hyper-V si verificano separatamente dalla VPS.
- Il controllo di disponibilità resta identico. Il server è pronto solo se sono confermati l'annuncio LAN, entrambi gli endpoint UDP e tutte le verifiche di campagna. Questo collaudo non abilita l'accesso di altri giocatori.

### Verifica della compatibilità dei DLC

Per tutti i profili, [compose.py](compose.py) riproduce le opzioni Linux `--dlc-trace --refresh-before-travel --init-compatibility` con `DlcTrace(..., before=True, compatibility=True)`. Il [sensore](../../sensor.py) aspetta il consenso di [travel_ready](../../dlc_trace.py) prima di chiamare `ServerTravel`. Con il server vuoto in MenuMap e il gestore inattivo, il codice chiede una sola volta `engine.DLCManager.RefreshDLC(True, False)`. Dopo la conclusione dell’enumerazione attende almeno sei secondi. L’annuncio LAN usa `refresh=False` per evitare un secondo aggiornamento. La verifica del contenuto e delle licenze rimane affidata al gioco.

Il controllo di avvio Windows verifica anche la sequenza registrata prima di dichiarare pronto il server. Per vedere i dettagli di una singola esecuzione, impostare `$observer` sul percorso della sua cartella privata `sdk_mods` e usare

```powershell
python -I -B -X utf8 experiments/windows/check_dlc.py --observer $observer
```

Il lettore incrocia `dlc.jsonl` e `startup.jsonl`. Quando manca la notifica `RefreshDLCComplete`, misura l’intervallo osservabile tra il primo campione stabile dopo l’enumerazione e il via al viaggio. Un campionamento tardivo può lasciare l’attesa indimostrata. Il campo `capped` segnala che un registro ha raggiunto il suo limite e descrive solo la cronologia raccolta. L’avvio esclude le tracce già sature.

Il nuovo controllo [check_dlc.py](check_dlc.py) ha confermato che il server nativo eseguiva già correttamente `RefreshDLC` in `MenuMap`. Dal primo campione stabile con enumerazione conclusa al via a `ServerTravel` sono trascorsi **6,729 e 7,006 secondi**. In `Interlude_P`, a gestore inattivo, tutti i valori richiesti erano presenti in entrambe le sessioni.

| Controllo | Valore osservato |
| --- | --- |
| Contenuti installati / rifiutati | 36 / 0 |
| `ContentPackages` | 21 |
| `NamedDLCCompatibilityBundles` | 21 |
| `HasCompatibilityData()` | `True` |
| `NeedsCompatibilityPack()` | `False` |

Il comando restituisce 0 per verifica riuscita, 3 per dati insufficienti e 4 per un’incongruenza. La sola build Steam non descrive lo stato dei DLC in memoria. Vedere il [confronto originale su Linux](../../docs/rapporti/PROVA-CAMPAGNA.md).

## 4. Verifica del primo ospite in una prova LAN autorizzata

### Preparare la rete e il client

Prima dell’ingresso verificare il server vuoto in `phase=serving` e la presenza di UDP 7777 e 14001 sullo stesso processo BL2. Durante il collaudo lo switch Hyper-V è passato temporaneamente da privato a interno, con accesso limitato al desktop e alla VM. I filtri hanno consentito solo il traffico UDP di gioco e di ricerca LAN. La VM è rimasta senza gateway, inoltri, NAT o accesso a Internet. Lo script di avvio non configura questo collegamento. Al termine ripristinare lo switch privato e i blocchi in entrambe le direzioni.

1. Sul desktop aprire Steam **online** con un secondo [account Steam](https://help.steampowered.com/it/faqs/view/71EA-CDCE-FB5C-82B3) autorizzato a giocare. Lasciare Steam offline nella VM del server. Disattivare Steam Cloud per BL2 sul client e usare una copia separata del salvataggio, conservando l’originale fuori dalla cartella del gioco.
2. Nelle opzioni di avvio di Borderlands 2 sul client sostituire `<IP_locale_client>` con l’IPv4 della scheda del desktop collegata alla rete di prova. Omettere le parentesi angolari. Non aggiungere l’indirizzo del server alla riga di comando.

   ```text
   -MULTIHOME=<IP_locale_client> -NoLauncher -Windowed -ResX=640 -ResY=360 -NoStartupMovies -forcelogflush
   ```

3. Avviare il gioco da Steam, attendere che SHiFT sia pronto nel menu e selezionare la copia del personaggio. Nella prova è stata usata Gaige di livello 50.
4. Selezionare **LAN** in **Opzioni di rete**, aprire **Trova partite** e premere **R** per aggiornare la lista. Selezionare la partita a The Dust. La lista mostrava livello 50 ed etichetta «Vero cacciatore». L’etichetta da sola non conferma la modalità UVHM.
5. Attendere il caricamento del personaggio e verificare separatamente l’equipaggiamento. Per uscire tornare al menu e controllare l’evento `Logout` e il ritorno a 0/1 giocatori sul server.

Un primo tentativo con avvio diretto del client offline aveva prodotto `dlgDlcCompatMismatch`. La prova riuscita ha cambiato più condizioni insieme, quindi la causa dell’errore resta da isolare. I controlli di compatibilità e delle licenze del gioco sono rimasti attivi.

### Verificare l’ingresso prima del logout

Il controllo è separato dall'avvio. [check_guest.py](check_guest.py) legge soltanto i flussi `world`, `join`, `startup` e il registro del motore. `$observer` indica la cartella della sonda della sessione corrente e `$log` il suo Launch.log. Misurare `$secondiUDP` sullo stesso processo di gioco e azzerare il conteggio in caso di interruzione. Il lettore non avvia il gioco né modifica la rete.

```powershell
python -I -B -X utf8 experiments/windows/check_guest.py --observer $observer --launch-log $log --udp-seconds $secondiUDP
```

Il campo `ready` del lettore riguarda l’ospite. Richiede `PreLogin` e `PostLogin`, un solo giocatore, zero personaggi locali, mappa The Dust e almeno dieci secondi di stabilità nel tempo reale e nel gioco. Per `equipment_loaded` servono anche l’applicazione dei dati del personaggio, dell’arma e dell’inventario e una successiva osservazione del personaggio equipaggiato. Una lista LAN visibile o una porta aperta non confermano un ingresso. Per `snapshot_ok=false` ripetere la lettura, controllando anche i limiti di raccolta. Un secondo tentativo o una disconnessione invalidano la verifica del primo ingresso.

## Implementazione e prossimi controlli

[export_server.py](export_server.py) riutilizza i generatori `round50` e `diagnosi50` e applica le patch con Git. Verifica le impronte delle sorgenti e del risultato. La copia contiene i moduli del dedicato e il modello di test PowerShell anonimo. Le quote Linux e le varianti con ritardo del client restano escluse.

[compose.py](compose.py) assembla i moduli nella sequenza di `platform_lab.py`. Per `round50` prepara gli stessi timeout a 120 secondi e le quattro opzioni di recupero della [prova originale](../diagnosi50/README.md). Sono impostazioni sperimentali. [check_empty.py](check_empty.py) riutilizza i criteri del laboratorio e rifiuta registri incompleti o cambiati durante la lettura.

Al primo ingresso il lettore delle missioni ha registrato un `NameError` dopo il caricamento del personaggio. Il profilo `empty` ora include la funzione `gp_guest` che individua il controller dell’ospite. [compose.py](compose.py) estrae questa funzione dal sorgente verificato e ne controlla le dipendenze prima di generare la sonda. Nella seconda prova il lettore ha registrato `entry` senza errori, con diario completo e nessuna missione attiva. Il registro delle missioni non ha prodotto un campione `before_logout`. Il registro degli ingressi ha confermato `Logout` e il conteggio dei giocatori è tornato a zero.

Resta da verificare la modalità effettiva nel gioco e da misurare un eventuale percorso The Dust → Sanctuary → The Dust sullo stesso processo Windows. Il [piano originale](../diagnosi50/WINDOWS.md) e i [criteri per il viaggio su Linux](../../docs/VIAGGI.md) distinguono il rientro automatico dal recupero manuale.
