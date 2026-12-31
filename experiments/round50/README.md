# Ripristino della selezione sulla VPS

Il secondo client di prova ha completato The Dust → Sanctuary → The Dust con Gaige di livello 50 e lo stesso processo dedicato. **Entrambi i rientri hanno richiesto una nuova ricerca LAN.** Il server ha osservato un ospite, zero personaggi locali, 287 missioni completate e 73 stazioni. Il terminale resta bloccato nel profilo ordinario.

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

Nel laboratorio il dedicato usa la campagna completa e le opzioni di andata e ritorno documentate nella [guida al ritorno](../../RITORNO-DUST.md) con `--native-rejoin --recover-dust`. Impostare insieme `BL2_LAB_RESUME=1` e `BL2_SELECTION_RECOVERY=1` solo sulla copia generata. Il laboratorio usa l'avvio rapido dopo almeno 10 secondi di selezione valida e il conto alla rovescia di 5 secondi. I timeout del driver nella copia sono 120 secondi.

Il codice nella directory `guest` va nel laboratorio separato del secondo client, accanto a `bl2-round50`. Il launcher `guest_peer.py trip` verifica l'ambiente di rete privato e il gruppo di processi della prova. È specifico della configurazione locale. Il ramo di recupero ammette una ricerca solo dopo il segnale verificato dal server.

## Prova di distribuzione dei datagrammi

Nel primo giro il socket UDP ha perso 70 pacchetti per ciascun rientro automatico e 139 e 125 in quelli manuali riusciti. La sola presenza di scarti non spiega il difetto. L'opzione sperimentale `BL2_PACED_GUEST=1` sul launcher del secondo client limita l'invio verso il gioco a 200 datagrammi al secondo, conservando l'ordine. La coda contiene al massimo 512 pacchetti. Scade dopo tre secondi e viene svuotata al cambio del socket. L'opzione è disattivata per impostazione predefinita.
