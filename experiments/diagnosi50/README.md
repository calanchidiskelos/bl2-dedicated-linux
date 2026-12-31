# Chi interrompe il ritorno automatico a The Dust?

**Il primo punto da controllare è la preparazione degli oggetti sul client.** Tra la richiesta di applicare il salvataggio e la rimozione del controller, al ponte del server manca la sequenza finale di datagrammi che si vede prima di ogni trasferimento riuscito. L'ultima risposta del dedicato non è necessaria perché il client smetta di trasmettere normalmente. Un evento precedente del server potrebbe comunque averlo indotto a fermarsi. Non abbiamo una chiamata esplicita che identifichi chi ha deciso di chiudere.

## Tre giri con il secondo client Steam sulla VPS

Ogni prova usa una copia di Gaige di livello 50, zero personaggi locali, 287 missioni completate e 73 stazioni. Il server è rimasto sullo stesso processo per entrambe le tratte e il recupero. Tra un giro e l'altro abbiamo creato un laboratorio nuovo. Nessun ingresso dal PC Windows.

| Fase | Passivo | Controllo dei 7 byte | Ritardo di 160 ms |
|---|---:|---:|---:|
| The Dust iniziale | 11,51 s | 11,85 s | 10,44 s |
| Sanctuary automatico | 9,24 s | 8,37 s | 9,16 s |
| The Dust automatico | Stop a 8,53 s | Stop a 11,88 s | Stop a 10,33 s |
| The Dust con una nuova ricerca LAN | 11,31 s | 10,70 s | 12,01 s |

Il cronometro parte dalla prima osservazione di `ClientApplySaveGame` sul dedicato. Si ferma a `ServerItemSaveGameDataCompleted` oppure, nei casi di stop, a `Destroyed`. I tempi escludono il caricamento della mappa. Nei tre ritorni automatici il server ha visto prima `ClientPublishCachedSaveGameToPRI` e `ServerUpdatePRIWithSaveGame`, poi la richiesta di applicazione. Sono mancate la conferma degli oggetti e le chiamate per applicare arma e inventario. Il campo `loaded` era vero in uno dei tre casi falliti e la sola indicazione del livello era 50 in tutti e tre.

Nei **9 ingressi riusciti su 12**, il ponte verso il server registra due o tre datagrammi da 764–768 byte negli ultimi 80 ms prima della conferma. Nei tre ritorni falliti arrivano 71, 81 e 69 datagrammi nella finestra osservata, con dimensioni massime di 239, 382 e 152 byte. Sono metadati di trasporto. Le dimensioni da sole non identificano il contenuto. L'intervallo è stato scelto dopo l'osservazione, quindi va ricontrollato con altri personaggi e altre prove.

## Controllo delle chiusure

Il tempo zero è l'inizio di `Destroyed` sul dedicato. La chiusura della porta del client è compresa fra l'ultima presenza e la prima assenza osservate nel suo ambiente isolato.

| Ritorno automatico | Logout dopo la rimozione | Porta UDP chiusa dopo | Ultimo datagramma dal client dopo la rimozione |
|---|---:|---:|---:|
| 1 | 16 ms | 3,419–3,430 s | 19 byte |
| 2 | 25 ms | 3,740–3,752 s | 52 byte |
| 3 | 14 ms | 2,567–2,578 s | 10 byte |

1. Nel giro passivo `Destroyed` precede la chiusura del socket anche nell'uscita volontaria «Salva ed esci». L'ordine cronologico da solo non prova l'origine della chiusura.
2. Nel secondo giro il ponte cerca la risposta da 7 byte vista nel primo giro, seguita da una di 4 byte. La condizione scatta solo durante l'uscita volontaria. La disconnessione automatica si ripete senza trattenere alcuna risposta in questa prova.
3. Nel terzo giro il ponte ritarda di 160 ms la consegna verso il client sulla tratta di ritorno, incluso il recupero. Dopo la conferma della rimozione blocca temporaneamente la coda in ordine di arrivo. Il verso client → server resta libero. Al ritorno automatico le ultime cinque risposte, compresa quella da 4 byte, restano in coda fino alla scomparsa della porta. Durante il blocco di circa 2,55 s il client invia solo un datagramma da 10 byte. Anche con lo stesso ritardo la nuova ricerca porta al caricamento degli oggetti. Il ritardo è una variabile sperimentale.

I contatori del kernel per i socket UDP osservati registrano zero perdite. Il ponte ha scartato separatamente datagrammi in assenza del destinatario e code associate a socket terminati. Non abbiamo osservato un'espulsione esplicita nei metodi visibili della prova. Alcuni percorsi del motore non erano esposti. Per chiudere la diagnosi serve osservare su entrambi i lati il primo evento di invio, ricezione o annullamento del canale degli oggetti, prima dello smontaggio del controller.

## Recupero e risorse

Dopo ciascun errore, il server ha ricaricato la destinazione vuota, ha ripristinato la selezione a 2/2 e ha accettato una ricerca LAN dal menu. In tutti i giri il risultato è `same_process=true`, `selection_recovered=true`, `manual_legs=[2]` e `sustained=false`. L'andata automatica è riuscita 3 volte su 3, il ritorno automatico 0 su 3 e il recupero 3 su 3. L'uscita normale ha aggiornato soltanto la copia del salvataggio di prova tra i file controllati. Il riferimento originale è rimasto integro.

Durante l'ultimo recupero la lista LAN mostrava «Vero cacciatore» a livello 50. Il controllo interno del personaggio richiede modalità 2. Confrontare al prossimo giro l'annuncio dopo la ricarica con la modalità effettiva del mondo.

| Misura Linux in MiB | Giro 1 | Giro 2 | Giro 3 |
|---|---:|---:|---:|
| Picco del gruppo del dedicato | 3584 | 2949 | 2771 |
| Picco riportato dal gruppo del client | 3862 | 3882 | 3901 |
| Minimo campionato di memoria disponibile sulla VPS | 6082 | 6068 | 5907 |

Il gruppo del client era persistente. I suoi picchi possono includere il periodo precedente al giro. I limiti dei due gruppi erano 4 e 5,25 GiB. Le misure coprono un solo ospite su Linux con Proton. Per la prossima fase vedi la [guida al laboratorio Windows](WINDOWS.md).

## Riprodurre la verifica locale

Da una copia del repository su Linux con Python 3 e GNU patch, il comando esporta in una cartella nuova i sorgenti del [profilo di livello 50](../round50/README.md), gli strumenti e i test. Non avvia il gioco né modifica il profilo ordinario.

```bash
labdir=$(mktemp -d)
python3 -B -I experiments/diagnosi50/prepare.py --vps-limits "$labdir/prova"
(cd "$labdir/prova/bl2-round50" && python3 -B -m unittest discover -q)
(cd "$labdir/prova/guest" && python3 -B -m unittest discover -q)
```

Le suite hanno superato 492 test del dedicato e 37 del client. Con `--vps-limits` la copia generata di `lab.py` include le quote della prova su questa VPS, fino a 8 vCPU e 4096 MiB per lo scope Steam del server. Omettere l'opzione per conservare i limiti di round50. L'esportatore controlla le impronte delle patch. `server.patch` aggiunge misure al dedicato. `diag.patch` parte dal ponte ospite di riferimento. `final.patch` e `clock.patch` sono due varianti indipendenti della copia diagnostica.

## Raccolta in laboratorio

Le prove reali richiedono due sessioni Steam distinte già isolate, copie del gioco e un riferimento compatibile di proprietà dell'operatore. Il supervisore della macchina e i dati privati restano esterni. Per il server usare la configurazione di [round50](../round50/README.md) con `--native-rejoin --recover-dust` e le quattro variabili `BL2_LAB_RESUME`, `BL2_SELECTION_RECOVERY`, `BL2_DELAY_REOPEN` e `BL2_EARLY_RETURN` a 1. La selezione attende almeno un secondo al ritorno automatico e dieci al recupero. È una differenza da isolare.

Nella sola copia di lavoro del secondo client, il launcher `guest_peer.py trip` usa il nome `lan_client.py`. Per riprodurre le tre prove scegliere rispettivamente `diag_client.py`, `final_client.py` o `clock_client.py` come nome dello script nel launcher e impostare `BL2_PACED_GUEST=1`. I controlli di isolamento vanno adattati alla macchina. Le varianti con ritardo servono esclusivamente per la diagnosi.

Per ogni giro usare una directory privata nuova per il server. Salvare lì l'uscita del laboratorio in `route.log` e quella del ponte in `bridge.log`. Dalla stessa directory lanciare `python3 -B -I clock_samples.py` quando il ponte e il socket sono pronti, prima della ricerca. Raccoglie campioni Linux per allineare l'orologio monotono del ponte a quello usato da Proton in questa prova. Il campionamento richiede un solo host e un solo giro per directory. Verificare sempre l'allineamento locale prima di usare questa conversione. Al termine, `python3 -B measure.py` produce per ingresso tempi e conteggi aggregati. `python3 -B -I timeline.py detail` è riservato all'ispezione locale. Tenere privati tutti i registri grezzi. Non si conservano i contenuti dei datagrammi.
