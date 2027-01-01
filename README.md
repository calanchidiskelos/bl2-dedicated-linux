# Borderlands 2 · Server dedicato su Windows

Questo è il ramo pubblico [`windows-native`](https://github.com/calanchidiskelos/bl2-dedicated-linux/tree/windows-native). Il server esegue Borderlands 2 direttamente in una VM Windows, senza personaggio locale. Il ramo [`main`](https://github.com/calanchidiskelos/bl2-dedicated-linux/tree/main) contiene il laboratorio Linux su Ubuntu con Steam e Proton.

**[Guida Windows](experiments/windows/README.md)** · Preparazione della VM, controlli offline, avvio a The Dust e ingresso di un ospite dalla lista LAN.

## Risultato su Windows

Il profilo `empty` ha avviato **The Dust** con un posto libero. In due sessioni separate un ospite è entrato via LAN con Gaige di livello 50. Il server ha applicato l’equipaggiamento circa 172 e 170 secondi dopo `PostLogin`. Dopo ogni `Logout` è tornato a 0/1 giocatori.

Sono passati 63 test Windows e 479 test portabili, con 13 esclusioni documentate. La prova in gioco riguarda un solo ospite a The Dust. Il viaggio a Sanctuary e il ritorno su Windows restano da collaudare.

## Prove precedenti su Linux con Proton

Abbiamo provato il percorso The Dust → Sanctuary → The Dust con Gaige di livello 50, 287 missioni completate e 73 stazioni sbloccate. Il processo del server è rimasto attivo durante ciascun giro. Il recupero manuale richiede una nuova ricerca LAN dopo il ripristino della selezione.

| Prove sulla VPS | Andata automatica | Ritorno automatico | Recuperi manuali riusciti |
| --- | ---: | ---: | ---: |
| [Primi quattro giri](experiments/round50/README.md) | 2/4 | 0/4 | 6/6 |
| [Tre giri con diagnostica](experiments/diagnosi50/README.md) | 3/3 | 0/3 | 3/3 |

Negli ultimi tre ritorni automatici manca la sequenza di datagrammi dal client che precede la conferma degli oggetti negli ingressi riusciti. Resta da identificare quale lato richieda per primo la chiusura del canale.

## Percorsi di approfondimento

| Obiettivo | Percorso |
| --- | --- |
| Ripetere la prova Windows | [Server nativo e client LAN a The Dust](experiments/windows/README.md) |
| Consultare il piano iniziale | [Migrazione da Linux a Windows](experiments/diagnosi50/WINDOWS.md) |
| Verificare la configurazione Linux | [Ambiente, limiti e collegamento LAN](docs/LABORATORIO.md) |
| Ripetere la prova Linux a livello 50 | [Esportazione separata del dedicato e del client](experiments/diagnosi50/README.md#riprodurre-la-verifica-locale) |
| Provare la campagna Linux con il PC a livello 51 | [Stazioni, viaggi e recupero](docs/VIAGGI.md) |
| Studiare mondo, ospite, diario e combattimento su Linux | [Prove su Interlude](docs/INTERLUDE.md) |
| Consultare i tentativi precedenti su Linux | [Primi avvii, LAN e compatibilità DLC](docs/ORIGINI.md) e [rapporti delle prove](docs/rapporti/README.md) |

## Test locali su Linux

Dalla radice del repository su Linux con Python 3.12, questi comandi controllano il profilo di base senza avviare Steam o BL2.

```bash
python3 -B -m unittest discover -q
python3 -B -I lab.py --help
```

Per le prove reali servono un’installazione del gioco, una sessione Steam autorizzata e una copia privata del salvataggio di prova. Conservare una copia di sicurezza separata. Il repository contiene soltanto sorgenti, modelli, test e documentazione. Salvataggi, account, log e ambienti di esecuzione restano fuori da Git.
