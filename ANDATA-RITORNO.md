# The Dust → Sanctuary → The Dust

Prova del 31 dicembre 2026 su server dedicato BL2 per Windows con Proton, senza GPU e senza personaggio locale. Una sola sessione LAN in rete isolata, un solo posto e una copia in memoria dei dati della campagna completata in Cacciatore definitivo a OP0. Il gioco sulla VPS non monta i salvataggi del PC.

La prova a vuoto ha completato entrambe le tratte senza riavviare il gioco. Il viaggio con ospite è sperimentale e richiede il nuovo client preparato per questa prova.

## Punto di partenza

Con la sola riconnessione, le due prove precedenti hanno registrato una disconnessione a 60,155 e 60,164 secondi di simulazione a Sanctuary. Nella prova successiva il server ha richiesto una pulizia prima della riapertura. Il giocatore è rimasto a Sanctuary fino all'uscita volontaria, 142,51 secondi dopo il secondo ingresso. Entrambi i controlli del livello 51 e dell'arma sono riusciti. Sul PC è cambiato soltanto `Save0002.sav`.

Il motore ha accettato la richiesta di pulizia a mappa vuota. I registri non indicano quando la pulizia è terminata. Non è stato stabilito un nesso causale tra la pulizia e la scomparsa della disconnessione.

## Regole della doppia tratta

- L'opzione esplicita `--round-trip` abilita la seconda tratta con `--terminal-reconnect --cleanup-before-rejoin`. Rimangono disponibili il profilo ordinario protetto e la prova a viaggio singolo.
- Il laboratorio controlla la continuità del processo di gioco usando il suo identificativo e il suo istante di avvio. Il registro finale conserva solo l'esito del confronto. Verifica anche l'ordine dei mondi nel registro del motore.
- Il server richiede che la destinazione sia vuota, ripristina le missioni e le stazioni e richiede una sola pulizia per arrivo. Il ritorno è consentito dopo il controllo di stabilità a Sanctuary. Con un ospite serve una nuova selezione al terminale. A server vuoto il ritorno avviene automaticamente.
- Il client PowerShell autorizza al massimo due cambi di porta dello stesso processo BL2. Il ponte mantiene la connessione SSH, sospende l'inoltro durante ogni cambio, scarta i pacchetti in ingresso durante la pausa e richiede traffico bidirezionale prima e dopo ciascuna riapertura.
- Per ogni destinazione con ospite servono una nuova ammissione, il livello 51, arma e inventario caricati, due conferme e almeno altri 75 secondi sia di tempo reale sia di simulazione. Il controllo incrocia il registro dei trasferimenti e i campioni del mondo. La permanenza a Sanctuary fra le tratte deve appartenere alla stessa ammissione.

## Prova a vuoto

Un solo processo BL2 ha attraversato `Interlude_P`, `SanctuaryAir_P` e di nuovo `Interlude_P`. Il gioco è rimasto privo di giocatori locali e remoti per tutti i 116 campioni. I sei controlli della sessione LAN hanno verificato un posto libero, il livello di riferimento 50 e la modalità Cacciatore definitivo alla partenza, alla riapertura e alla fine di ciascuna tratta.

| Misura | Sanctuary | The Dust |
|---|---:|---:|
| Riapertura dalla richiesta | 15,52 s | 13,99 s |
| Tempo della mappa al controllo finale | 85,02 s | 81,02 s |
| Missioni completate | 287 | 287 |
| Stazioni registrate | 73 | 73 |

Esito positivo per `same_process`, `route_verified`, `reopened` e `lan_retained`. Il laboratorio si è chiuso con codice 0. I tempi della mappa sono distinti da quelli misurati a partire dalla richiesta.

## Prova dal PC Windows

Il viaggio singolo con un ospite è riuscito. L'esito a vuoto e il collaudo del ponte con datagrammi sintetici non bastano a confermare il ritorno di un giocatore collegato.

## Riproduzione e limiti

Le opzioni complete e la preparazione del client privato sono nel [README](README.md). Il comando `python3 -B -m unittest -q` ha superato 416 test. Una prova con datagrammi sintetici su loopback isolato ha verificato due cambi di porta consecutivi nella stessa sessione. Le prove con il gioco richiedono un ambiente già configurato, una copia propria del gioco e un riferimento di campagna compatibile.

La sequenza si ferma dopo il ritorno a The Dust. Non sono stati verificati cicli illimitati, altre destinazioni, diversi giocatori, accesso pubblico o salvataggio dei progressi del mondo. Il laboratorio non ha aperto porte pubbliche né modificato il firewall.
