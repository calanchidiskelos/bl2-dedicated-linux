# Caustic Caverns con accesso dalla modalità LAN

Il dedicato esegue il processo di Borderlands 2 nella VM in modalità server, senza finestra di gioco e senza personaggio dell’host. Caustic Caverns è l’unica mappa offerta ai giocatori. Il profilo `caverns4` mantiene `Caverns_P` con quattro posti per gli ospiti.

Questo prototipo usa la ricerca LAN del gioco. Non registra la sessione su SHiFT. Ogni partecipante deve poter eseguire il client PowerShell sullo stesso Windows che esegue il gioco. Un browser che mostra GeForce NOW non soddisfa questo requisito. Lo ZIP del server contiene un riferimento di campagna esclusivo per il dedicato. Il giocatore deve lasciare intatti gli slot dei personaggi sul PC. Servono installazioni autorizzate e compatibili.

## Stato del collaudo

| Prova | Risultato |
| --- | --- |
| Processo dedicato nella VM | 0 giocatori locali, 0 ospiti, 4 posti LAN liberi e controlli di viaggio attivi |
| Ponte sulla VPS con scheda interna della VM | Quattro canali riservati, quinto respinto, nessun datagramma inviato al gioco |
| Ponte su loopback con servizi UDP simulati | Ricerca e gioco su porte distinte, isolamento di quattro connessioni, rilascio e riutilizzo di un posto |
| TLS su loopback | Collegamenti con certificato temporaneo, quattro sessioni e rifiuto della quinta |
| Windows PowerShell e ponte su loopback | Ricerca, risposta e due scambi di gioco fino a 4096 byte con processo e rete di prova |
| Ingresso in Caustic Caverns tramite il ponte | Un client reale sulla VPS ha raggiunto il dedicato attraverso il ponte. Quattro ingressi simultanei restano da verificare |

Un canale aperto può appartenere a un giocatore ancora al menu. Per confermare l’ingresso servono la registrazione nel mondo, il caricamento del personaggio e la verifica dal PC.

### Primo ingresso e rientro

Il profilo usa la [selezione del personaggio](NOTE-TECNICHE.md#personaggio-di-livello-1) prima di applicare il salvataggio. I valori di `game_state` e `gri_state` in `join.jsonl` indicano le fasi di partenza del gioco e della replica. Sono indipendenti dai quattro posti della partita.

1. Nella prova di controllo il server ha registrato `PostLogin` con stati 2/2. Dopo 122 secondi ha applicato il personaggio. Dopo 168 secondi ha applicato l’inventario di Gaige al livello 50. Il ponte aveva trasmesso la ricerca, ma il gioco aveva ricevuto direttamente la risposta della VM e si era connesso senza usare il canale di gioco del ponte.
2. Sullo stesso processo dopo `Logout`, il successivo `PostLogin` è avvenuto in 4/4. Il ponte ha trasmesso 1139 datagrammi verso il gioco e 1699 al ritorno. Il server ha creato il personaggio al livello 1 senza applicare il salvataggio o l’inventario. Anche con `loaded=true`, il livello del salvataggio era zero. Il solo indicatore `loaded` è insufficiente.
3. Per ripetere la prova a vuoto, attendere l’uscita dell’ultimo ospite e due letture aggiornate senza giocatori o identità. Fermare e riavviare il processo dedicato con i comandi della VM. Prima di collegarsi controllare 2/2 nel nuovo registro. Evitare di scrivere direttamente stati, livelli o inventari. Il riavvio è una misura provvisoria. Il rientro a caldo e l’ingresso con altri giocatori presenti sono ancora da risolvere.

**Prova riuscita con il client rigenerato.** Dopo il riavvio il server ha rilevato la selezione 2/2 e ha registrato il primo ospite in `Caverns_P`. Il ponte usava `--beacon-mode shared`, il client `-LocalProbe`. Durante la prova due regole temporanee sul solo eseguibile del gioco bloccavano il collegamento UDP diretto alla porta 7777 della VM e la ricezione diretta del suo annuncio sulla 14001. Verificare che il profilo attivo dell’interfaccia interna applichi effettivamente i filtri. La sola presenza di regole configurate non basta.

| Misura | Esito |
| --- | --- |
| Trasporto locale | Una ricerca e una risposta. 3790 datagrammi inviati e 2383 ricevuti, zero scarti segnalati dallo script |
| Tempo dal `PostLogin` | `ClientApplySaveGame` a 121,7 s e `ApplyInventorySaveGameData` a 153,9 s |
| Personaggio | Gaige 50 con arma e scudo, tre posti liberi |
| Movimento | Distanza massima di 104,1 unità dall’origine durante prove di salto. Solo 0,4 unità nette alla fine |
| Spari | Cinque munizioni consumate, cinque `WeaponFired`, quindici `AddProj`, nessun indice valido rilevato dalla sonda |
| Chiusura del ponte | Disconnessione al menu, `Logout`, zero ospiti e quattro posti nuovamente disponibili |

Il test usa loopback e rete privata della VM. Restano da provare un accesso da Internet, la marcia continua, gli impatti e la visibilità dei proiettili, la permanenza nella mappa ai terminali e quattro giocatori reali.

La sonda scrive `sdk_mods/community_play.json` durante la presenza di un solo personaggio e registra l’ultimo campione con `active=false` all’uscita. Confrontare il PID con la sessione corrente. Le distanze sono campionate in unità di gioco e possono includere il salto. I conteggi di `WeaponFired` e `AddProj` misurano fasi diverse dello stesso tiro. Non sommarli e non dedurne il numero di impatti o la visibilità sul client.

## Per il giocatore

**La modalità pubblica senza LAN è l’obiettivo del progetto.** Le istruzioni seguenti servono solo per prove concordate con il gestore di un ponte attivo.

Usare un PC Windows con PowerShell 5.1 e la propria copia del gioco. L’indirizzo seguente è solo un esempio. Occorre un servizio attivo e il nome DNS fornito dal gestore.

Per ridurre il carico durante il collaudo, impostare i **dettagli grafici al minimo** e usare [720 × 576 in finestra con limite a 30 FPS](README.md#grafica-per-i-test). Il ponte PowerShell lascia invariate le impostazioni del gioco.

1. Avviare Borderlands 2 da Steam, attendere il menu e il caricamento dei DLC, scegliere il personaggio. Per il collaudo usare una copia di prova con backup dei salvataggi.
2. Dalla cartella del client eseguire `.\BL2-Community.ps1 -Server bl2.example.org` in PowerShell. Il client verifica il certificato del server. Non richiede password Steam o credenziali della VPS.
3. A «Canale pronto» scegliere **LAN → Trova partite** entro tre minuti. Selezionare la partita di Caustic Caverns appena appare. Il ponte attende traffico di gioco entro 90 secondi dalla risposta.
4. Lasciare aperto PowerShell mentre si gioca. Uscire dalla partita prima di chiudere il ponte con Ctrl+C. Per una nuova ricerca avviare di nuovo lo script.

## Per chi gestisce il server

Il client PowerShell è disponibile nei [download del progetto](../../README.md#download). Per rigenerarlo dalla radice del pacchetto usare Python 3.12. Il generatore controlla il contenuto con SHA-256 e crea il file solo se il percorso è libero. Distribuire solo il client e le istruzioni ai giocatori.

```powershell
python -I -B experiments/windows/community_client.py .\BL2-Community.ps1
```

Avviare il [profilo LAN caverns4](README.md#caustic-caverns-a-mappa-fissa) e controllare lo stato nella VM. Per le prove del ponte è necessario un collegamento interno dedicato tra VPS e VM. Il laboratorio usa la sottorete di esempio `192.0.2.48/30`, senza gateway nella VM. Limitare le comunicazioni al solo host `192.0.2.49` verso `192.0.2.50` sulle porte UDP 14001 e 7777 e alle risposte corrispondenti. Il firewall della VM deve consentire al processo dedicato di riceverle. Evitare NAT e inoltri pubblici di queste porte.

```powershell
python -I -B experiments/windows/community_bridge.py --check-link --beacon-mode shared
python -I -B experiments/windows/community_bridge.py --beacon-mode shared
```

Il primo comando verifica la prenotazione dei socket, senza verificare le risposte del gioco. Il secondo resta in ascolto solo su `127.0.0.1:17777`. In questa configurazione usare `.\BL2-Community.ps1 -LocalProbe` sullo stesso computer del ponte. In locale la normale ricerca LAN potrebbe vedere anche il server direttamente. Verificare che aumentino i contatori di ricerca e di gioco del ponte. Al termine fermare il processo e ripristinare l’isolamento della VM.

### Ricerca su Windows

Il test sulla VPS ha rilevato una finestra di ricerca di circa due secondi. Il client verifica la porta del gioco con `GetExtendedUdpTable`, tramite un piccolo modulo C# compilato in memoria da PowerShell. Le macchine con criteri che impediscono `Add-Type` non possono usare questa versione. Il PC deve poter ricevere localmente le richieste UDP 14001 ed avere libera la porta di loopback UDP 7777.

Il dedicato risponde anche in broadcast sulla 14001. Il ponte invia la richiesta solo alla VM e ascolta sia sulla porta sorgente sia sulla 14001 della scheda privata. La modalità predefinita `broadcast` riserva la porta durante la ricerca. Usare `shared` solo se il gioco gira sulla stessa VPS, con il ponte locale. Le modalità diagnostiche `unicast` e `fixed` provano rispettivamente la sola porta effimera e la sola 14001. Le ricerche condivise sono serializzate. Una risposta molto tardiva dalla stessa VM può sovrapporsi a una ricerca successiva.

Nella risposta di 203 byte osservata, il gioco legge la destinazione dalla posizione 16 dell’annuncio LAN. Il client verifica l’indirizzo della VM e la porta 7777 prima di sostituire i soli quattro byte IPv4 con `127.0.0.1`. I datagrammi successivi di gioco restano invariati. Una ricerca senza risposta inoltrata o una sessione con zero datagrammi di gioco nel ponte non dimostrano l’accesso tramite il ponte.

### Collaudo remoto controllato

La modalità remota richiede una specifica interfaccia IPv4 della VPS, un nome DNS, un certificato valido per quel nome e una chiave PEM leggibile solo dal servizio. Tenere la chiave fuori dal repository. Preparare separatamente il firewall per TCP 17777, iniziando dal solo PC di collaudo. Il comando non modifica firewall, DNS o Hyper-V. Usare un account di servizio senza privilegi amministrativi. Esempio con variabili da impostare sulla VPS.

```powershell
python -I -B experiments/windows/community_bridge.py --beacon-mode broadcast --publish --bind $IndirizzoVps --cert $CatenaPem --key $ChiavePem
```

Il ponte accetta al massimo quattro collegamenti attivi, con una porta UDP dedicata per ricerca e una per gioco per ciascun ospite. Le destinazioni sono fisse. TLS autentica il server al client. Il ponte non autentica i singoli giocatori e un utente può occupare più posti. Prima dell’apertura generale restano da collaudare la gestione degli abusi, la latenza del trasporto TCP e gli ingressi simultanei. I controlli di licenza, DLC e compatibilità restano quelli del gioco.

## Conteggio dei posti

Il sensore aggiorna `sdk_mods/community_status.json` nella VM circa ogni due secondi, indipendentemente dal limite delle registrazioni diagnostiche. Il supervisore controlla processo e freschezza entro 15 secondi e riporta il risultato in `status.json`. Usa il tempo monotono della VM. Non confrontare quel valore con l’orologio della VPS.

- `open` indica che giocatori, identità replicate e posti LAN concordano e c’è spazio.
- `full` indica quattro giocatori e zero posti. Il server è pronto ma non accetta altri ospiti.
- `transition` indica contatori discordanti, per esempio durante un ingresso.
- `unavailable` indica che manca un requisito della sessione. `unknown` indica una lettura assente, scaduta o non valida.

Controllare anche la freschezza di `checked_at` e il processo del supervisore. Un ultimo file di stato può sopravvivere a un arresto. Il ponte conta le proprie connessioni separatamente e non legge dati dei personaggi.
