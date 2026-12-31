# Ripristino della selezione sulla VPS

Nel giro di riferimento il secondo client di prova ha completato The Dust → Sanctuary → The Dust con Gaige di livello 50 e lo stesso processo dedicato. Entrambi i rientri hanno richiesto una nuova ricerca LAN. Le prove successive sono riportate sotto. Il server ha osservato un ospite, zero personaggi locali, 287 missioni completate e 73 stazioni. Il terminale resta bloccato nel profilo ordinario.

## Perché ricaricare la destinazione vuota

Quando il server è già in partita, i due stati interni del gioco e dei dati replicati valgono 4/4. Rientrando in quella fase, il client aveva aperto il canale di replica senza pubblicare il salvataggio. Il personaggio era comparso al livello 1 e senza arma.

Il profilo sperimentale verifica la chiusura dell'ingresso interrotto, l'assenza di salvataggi in corso e due volte l'assenza di giocatori. Chiede al motore di ricaricare la stessa destinazione una volta sola. Verifica che il tempo di mappa sia ripartito, che gli stati interni valgano 0/0 e che il diario sia valido. Dopo due chiamate a `UpdateStartGameState`, controlla la selezione a 2/2 e abilita una ricerca LAN per quella tratta. La ricerca dal menu richiede ancora l'operatore.

| Secondi sul server | Sanctuary | The Dust |
|---|---:|---:|
| Dalla partenza alla disconnessione automatica | 57,0 | 55,8 |
| Dalla partenza alla disponibilità della ricerca | 92,7 | 90,1 |
| Dalla partenza alla prima conferma con arma | 174,1 | 186,9 |
| Osservazione dopo la seconda conferma | 79,5 | 78,2 |

Al ritorno il client ha pubblicato i dati dopo 12,2 secondi dall'inizio del nuovo ingresso. Il server ha applicato arma e inventario a 58,5 secondi. Il controllo ha dato `selection_recovered=true`, `same_process=true` e `sustained=false`. L'uscita è avvenuta con «Salva ed esci» sulla copia privata. Nessuna prova con più giocatori.

## Preparare la copia e verificare i sorgenti

Da una copia del repository su Linux con Python 3 e GNU patch, scegliere una destinazione nuova. La preparazione controlla impronte e percorsi ed esporta solo i sorgenti e il modello necessario ai test. L'esempio seguente esegue soltanto le verifiche locali.

```bash
labdir=$(mktemp -d)
python3 -I -B experiments/round50/prepare.py "$labdir/bl2-round50"
(cd "$labdir/bl2-round50" && python3 -B -m unittest discover -q)
(cd experiments/round50/guest && python3 -B -m unittest -q test_lan_client)
```

Le prove reali richiedono due ambienti Steam già configurati e isolati, la versione Windows di BL2 e una copia di prova del proprio salvataggio. Il pacchetto esclude i dati privati, i giochi e le sessioni. I limiti di memoria, le attese e il controllo del livello 50 sono specifici della copia sperimentale. La radice conserva i controlli del profilo di livello 51.

Nel laboratorio il dedicato usa la campagna completa e le opzioni di andata e ritorno documentate nella [guida al ritorno](../../docs/rapporti/RITORNO-DUST.md) con `--native-rejoin --recover-dust`. Impostare insieme `BL2_LAB_RESUME=1` e `BL2_SELECTION_RECOVERY=1` solo sulla copia generata. Di base il laboratorio usa l'avvio rapido dopo almeno 10 secondi di selezione valida e il conto alla rovescia di 5 secondi. I timeout del driver nella copia sono 120 secondi.

Il codice nella directory `guest` va nel laboratorio separato del secondo client, accanto a `bl2-round50`. Il launcher `guest_peer.py trip` verifica l'ambiente di rete privato e il gruppo di processi della prova. È specifico della configurazione locale. Il ramo di recupero ammette una ricerca solo dopo il segnale verificato dal server.

## Prova di distribuzione dei datagrammi

Nel primo giro il socket UDP ha perso 70 pacchetti per ciascun rientro automatico e 139 e 125 in quelli manuali riusciti. La sola presenza di scarti non spiega il difetto. L'opzione sperimentale `BL2_PACED_GUEST=1` sul launcher del secondo client limita l'invio verso il gioco a 200 datagrammi al secondo, conservando l'ordine. La coda contiene al massimo 512 pacchetti. Scade dopo tre secondi e viene svuotata al cambio del socket. L'opzione è disattivata per impostazione predefinita.


## Risultati sul secondo client Steam nella rete privata

Ogni riga riguarda un giro completo con Gaige di livello 50. Il server ha mantenuto lo stesso processo tra le mappe di ciascun giro. Il viaggio comporta una breve interruzione e un nuovo ingresso. “Automatico” indica che il client è rientrato da solo. “Ricerca” indica un tentativo automatico fallito, seguito dal recupero con una ricerca nel menu LAN.

| Variante | Sanctuary | The Dust | Perdite sul socket UDP del gioco | Scarti del ponte |
|---|---|---|---:|---:|
| Riferimento | Ricerca | Ricerca | 547 | 60 |
| Invio regolato | Automatico | Ricerca | 0 | 58 |
| Invio regolato e riapertura dopo almeno 16 s | Automatico | Ricerca | 0 | 19 |
| Avvio anticipato al ritorno e più risorse | Ricerca | Ricerca | 0 | 97 |

Il totale UDP somma le perdite rilevate dal sistema sui socket della partita, incluso l'ingresso iniziale. Il ponte conta separatamente i datagrammi che non ha inoltrato. Con l'invio regolato, 57 sono arrivati senza destinatario e uno era rimasto in coda alla chiusura del vecchio socket. Nessuna scadenza o saturazione della coda. Picco di 119 datagrammi, attesa massima di 647 ms.

Con l'invio regolato il server ha confermato il personaggio armato a Sanctuary dopo 66,8 s dalla partenza. Al ritorno, 40,4 s dopo la riapertura, il gioco ha registrato l'uscita tra `ClientApplySaveGame` e la prima conferma di completamento degli oggetti. Al secondo ingresso su The Dust il server ha applicato l'inventario dopo 56,7 s da `PreLogin`. Il personaggio era equipaggiato a 170,8 s dalla partenza. Per ogni tratta il server ha ricontrollato l'equipaggiamento e la campagna per almeno altri 75 s dalla seconda conferma.

Portare l'attesa minima di riapertura da 4 a 16 s ha lasciato invariato l'esito. A Sanctuary il server ha confermato il personaggio armato a 82,0 s dalla partenza. A The Dust il client è uscito a 37,8 s dalla riapertura. Il recupero ha riportato arma e inventario a 176,9 s dalla partenza. Il ponte ha scartato 17 datagrammi senza destinatario e due associati a socket chiusi. Le prove mostrano che la disconnessione può ripetersi anche quando il contatore delle perdite UDP resta a zero.

### Varianti di temporizzazione

Le opzioni sono locali al processo. Applicarle solo al comando che avvia il laboratorio. La preparazione e le suite di test si eseguono senza impostarle.

* Con `BL2_DELAY_REOPEN=1` in aggiunta alle due opzioni del server, il dedicato aspetta almeno 16 s dopo la selezione a 2/2. Prima di riaprire controlla di nuovo mondo vuoto, stati e campagna. Il recupero mantiene il minimo originale di 4 s.
* Con anche `BL2_EARLY_RETURN=1` il minimo tra i due controlli della selezione dell'ospite passa da 10 a 1 s soltanto nel ritorno automatico a The Dust. Entrambi gli orologi devono avanzare. Il conto alla rovescia di BL2 resta a 5 s. L'andata e i recuperi manuali conservano i 10 s.
* La serie di prove con queste opzioni usa sempre `BL2_PACED_GUEST=1` sul client. I tempi di rete restano gli stessi.

La copia per la VPS limita il gruppo del dedicato a 2688 MiB con soglia di rallentamento a 2624 MiB e richiede almeno 4180 MiB disponibili. Il supervisore locale delle prove verifica anche almeno 4224 MiB alla partenza e ferma solo il gruppo di prova sotto 1400 MiB disponibili o in caso di pressione di memoria elevata. Il supervisore specifico della VPS è esterno al pacchetto.

### Prova con avvio anticipato e più risorse

La quarta prova ha mantenuto la riapertura dopo almeno 16 s e l'invio regolato, aggiungendo `BL2_EARLY_RETURN=1`. I due processi hanno potuto condividere 8 vCPU al posto del limite di 2 ciascuno. I limiti temporanei sono saliti a 4 GiB per il dedicato e 5,25 GiB per il client. Queste impostazioni sono esterne al codice del laboratorio. Durante il giro i contatori di limitazione CPU non sono aumentati. Le risorse e i tempi sono cambiati insieme, quindi la prova non misura separatamente l'effetto di ciascuna modifica.

| Misura in secondi | Sanctuary | The Dust |
|---|---:|---:|
| Selezione valida prima del conto alla rovescia automatico | 10,0 | 1,56 |
| Riapertura LAN fino alla disconnessione | 32,0 | 24,8 |
| Prima richiesta di applicare il salvataggio fino alla disconnessione | 9,14 | 10,34 |
| Nuovo ingresso manuale fino all'applicazione dell'inventario | 37,1 | 42,8 |
| Partenza dalla mappa precedente fino alla prima conferma con arma | 155,4 | 173,6 |

Il ponte ha scartato 95 datagrammi senza destinatario durante la transizione e due rimasti in coda alla chiusura del vecchio socket. Nessuna scadenza della coda.

Il conto alla rovescia è rimasto a 5 s. Al ritorno manuale la selezione è stata verificata per 10,55 s. Entrambi i tentativi automatici si sono interrotti dopo `ClientApplySaveGame` e prima di `ServerItemSaveGameDataCompleted`. Gli ingressi dal menu hanno completato il trasferimento. Il controllo finale ha registrato `same_process=true`, `selection_recovered=true`, `manual_legs=[1,2]` e `sustained=false`.

Il ripristino della selezione ha consentito di riprendere la mappa in tutti e sei i recuperi dei quattro giri. La riconnessione automatica resta sperimentale. Le impostazioni anticipate sono facoltative. Per distinguere l'origine della chiusura serviranno misure sincronizzate sui due lati della connessione.
