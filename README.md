# Borderlands 2 · Server dedicato Windows

**Caustic Caverns è l’unica mappa giocabile.** Il profilo `caverns4` offre quattro posti per gli ospiti, senza un personaggio dell’host. Il processo di gioco gira in modalità dedicata. Il server blocca le richieste di viaggio verso altre mappe.

**L’obiettivo è aprire il server online a tutti, senza LAN**, direttamente dal matchmaking ufficiale SHiFT. La registrazione pubblica del dedicato è ancora in sviluppo.

Oggi il collaudo usa **LAN → Trova partite** e un ponte di prova per Windows. Un ospite reale è entrato a Caustic Caverns con il proprio personaggio di livello 50 e l’inventario. Restano da verificare quattro giocatori simultanei, il rientro a caldo, le uscite di zona e la visibilità degli impatti.

## Download

| File | A chi serve |
| --- | --- |
| [Server Windows · Caustic Caverns (ZIP)](https://github.com/calanchidiskelos/bl2-dedicated-windows/raw/refs/heads/main/downloads/BL2-Server-Windows-Caustic-Caverns.zip) | Al gestore del server fisico. Include sorgenti, guida, controlli, ponte e riferimento di campagna. |
| [Client di prova per Windows (ZIP)](https://github.com/calanchidiskelos/bl2-dedicated-windows/raw/refs/heads/main/downloads/BL2-Community-Windows.zip) | Ai giocatori su PC per le prove concordate con il gestore del ponte LAN. |
| [Save0003.sav](https://github.com/calanchidiskelos/bl2-dedicated-windows/raw/refs/heads/main/input/Save0003.sav) | Già incluso nello ZIP del server in `input`. Serve solo per inizializzare il mondo. |
| [SHA-256 dei download](https://github.com/calanchidiskelos/bl2-dedicated-windows/blob/main/downloads/SHA256SUMS.txt) | Per verificare gli archivi e il riferimento prima dell’uso. |

### Trasferimento su un nuovo server dedicato

1. Scaricare lo ZIP del server. In PowerShell, dalla cartella del download, confrontare il risultato di `Get-FileHash .\BL2-Server-Windows-Caustic-Caverns.zip -Algorithm SHA256` con il valore pubblicato.
2. Seguire la [guida Windows per il server fisico e la VM](experiments/windows/README.md). Il collaudo usa Hyper-V e Windows Server 2025 con Esperienza desktop. Estrarre il pacchetto in una cartella nuova nella VM, per esempio `C:\BL2`.
3. Installare separatamente Steam, una copia autorizzata di Borderlands 2, Python 3.12 x64 e le librerie Visual C++ x86. Procurarsi l’archivio originale di Willow2 SDK v3.8 indicato nella guida. Usare un account di prova e mantenere la rete isolata durante il primo avvio.
4. Verificare il profilo `caverns4`, poi avviare il server e controllare che tutti e quattro i posti siano liberi. Per una prova con un giocatore seguire la [guida del ponte LAN](experiments/windows/COMMUNITY.md).

Per ridurre il carico durante i test, sul **PC del giocatore** impostare i dettagli grafici al minimo e usare una risoluzione bassa. Per le prossime prove usare [720 × 576 in finestra con limite a 30 FPS](experiments/windows/README.md#grafica-per-i-test).

**Tenere `input\Save0003.sav` fuori da `SaveData`.** Il file contiene solo i dati che il server legge per ricostruire il mondo, con 287 missioni e 73 stazioni. È privo di personaggio giocabile, inventario e identificativi personali. Non serve ai giocatori. Il pacchetto non contiene file del gioco, credenziali, profili Steam, immagini della VM o chiavi private.

## Sviluppo e verifiche

[27 risorse per il server](experiments/windows/RISORSE.md) · [Apri il PDF](experiments/windows/Borderlands2_Link_Server.pdf)

La raccolta include riferimenti su rete, mappe, mod, Unreal Engine 3, sincronizzazione e strumenti di sviluppo. Entrambi i formati sono inclusi nello ZIP del server.

- [Compatibilità DLC, caricamento del personaggio e spari](experiments/windows/NOTE-TECNICHE.md)
- [Stato delle prove online con Spark e SHiFT](experiments/windows/SPARK.md)
- [Catalogo delle mod e guida all’SDK Willow2](https://bl-sdk.github.io/willow2-mod-db/) per consultare le FAQ e gli strumenti di sviluppo. Per partecipare ai test non occorre installare mod.

Per eseguire i test da PowerShell nella cartella estratta servono Python 3.12 e Windows PowerShell. La prova TLS con certificato temporaneo richiede anche il modulo Python `cryptography`. I test usano dati di prova e connessioni locali, senza avviare Steam o il gioco.

```powershell
python -B -X utf8 -m unittest discover -s experiments/windows -p 'test_*.py' -q
python -I -B -X utf8 experiments/windows/portable_tests.py
```

I moduli del dedicato sono già integrati. L’esportazione controlla i sorgenti con SHA-256 prima di comporre il server. Le prove storiche su altre mappe sono conservate per la diagnosi. Non fanno parte della partita offerta agli ospiti.

Per ricreare i due ZIP e i valori SHA-256 in una cartella nuova usare `python -I -B experiments/windows/package_windows.py pacchetti`. Il generatore accetta solo il riferimento di campagna distribuito e la lista esplicita di file del progetto.

Progetto sperimentale indipendente per Windows. Ogni partecipante deve avere una copia compatibile del gioco. Restano attivi i controlli originali sulle licenze e sui DLC.
