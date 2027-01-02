# BL2 Dedicated Linux

Questa raccolta documenta le prove del dedicato per Borderlands 2 con un ospite, senza GPU fisica e senza personaggio host. Il laboratorio Ubuntu con Steam e Proton è stato chiuso. Lo sviluppo prosegue su Windows. Per riprendere il lavoro, consulta la [guida Windows](experiments/diagnosi50/WINDOWS.md) e parti dalla [prova su una sola mappa](experiments/diagnosi50/WINDOWS.md#prima-prova-su-una-sola-mappa).

**Risultati su Ubuntu** · Il caricamento del personaggio e il recupero dal menu funzionano con un ospite. Il ritorno automatico a The Dust si interrompe durante il trasferimento degli oggetti. Il profilo ordinario mantiene bloccati i viaggi al terminale. Le prove con più ospiti e l’accesso pubblico restano da verificare.

[Passaggio a Windows](experiments/diagnosi50/WINDOWS.md) · [Ultima diagnosi](experiments/diagnosi50/README.md) · [Laboratorio Linux](docs/LABORATORIO.md) · [Rapporti delle prove](docs/rapporti/README.md)

## Risultati con il secondo client Steam

Abbiamo provato il percorso The Dust → Sanctuary → The Dust con Gaige di livello 50, 287 missioni completate e 73 stazioni sbloccate. Il processo del server è rimasto attivo durante ciascun giro. Il recupero manuale richiede una nuova ricerca LAN dopo il ripristino della selezione.

| Prove sulla VPS | Andata automatica | Ritorno automatico | Recuperi manuali riusciti |
| --- | ---: | ---: | ---: |
| [Primi quattro giri](experiments/round50/README.md) | 2/4 | 0/4 | 6/6 |
| [Tre giri con diagnostica](experiments/diagnosi50/README.md) | 3/3 | 0/3 | 3/3 |

Negli ultimi tre ritorni automatici manca la sequenza di datagrammi dal client che precede la conferma degli oggetti negli ingressi riusciti. Resta da identificare quale lato richieda per primo la chiusura del canale.

## Da dove iniziare

| Obiettivo | Percorso |
| --- | --- |
| Preparare la VPS Windows | [Risorse, dipendenze e passaggi da adattare](experiments/diagnosi50/WINDOWS.md). Il programma di avvio in questo repository dipende da Linux. |
| Verificare la configurazione Linux | [Ambiente, limiti e collegamento LAN](docs/LABORATORIO.md) |
| Ripetere la prova a livello 50 | [Esportazione separata del dedicato e del client](experiments/diagnosi50/README.md#riprodurre-la-verifica-locale) |
| Provare la campagna completa con il PC a livello 51 | [Stazioni, viaggi e recupero](docs/VIAGGI.md) |
| Studiare mondo, ospite, diario e combattimento | [Prove su Interlude](docs/INTERLUDE.md) |
| Consultare i tentativi precedenti | [Primi avvii, LAN e compatibilità DLC](docs/ORIGINI.md) |

## Test locali

Dalla radice del repository su Linux con Python 3.12, questi comandi controllano il profilo di base senza avviare Steam o BL2.

```bash
python3 -B -m unittest discover -q
python3 -B -I lab.py --help
```

Per le prove reali servono un’installazione del gioco, una sessione Steam autorizzata e una copia privata del salvataggio di prova. Conservare una copia di sicurezza separata. Il repository contiene soltanto sorgenti, modelli, test e documentazione. Salvataggi, account, log e ambienti di esecuzione restano fuori da Git.
