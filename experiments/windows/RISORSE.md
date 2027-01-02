# Risorse per il server di Borderlands 2

[Apri il PDF originale con i 27 collegamenti](Borderlands2_Link_Server.pdf) · [Guida Windows](README.md) · [Prove con un ospite](COMMUNITY.md)

Il dedicato usa **Caustic Caverns** (`Caverns_P`) e il profilo `caverns4`. Per avviarlo seguire la guida Windows. Le mod e gli editor elencati qui sono facoltativi. Il collaudo usa una copia Steam pulita e il progetto prepara separatamente la copia del server.

## 1. Dalla LAN a Internet

La prova con *Online Public* descritta nel PDF riguarda il menu del gioco. Per il dedicato l’accesso tramite matchmaking pubblico resta da verificare. Il [rapporto su Spark e SHiFT](SPARK.md) documenta a che punto si ferma la registrazione.

- [Supporto Borderlands](https://support.borderlands.com/hc/it/articles/40343193396883-Borderlands-Risoluzione-dei-Problemi-Generali-della-rete) — Guida in italiano ai problemi di rete e al tipo di NAT.
- [TCPView per Windows](https://learn.microsoft.com/it-it/sysinternals/downloads/tcpview) — Mostra le porte TCP e UDP associate a `Borderlands2.exe`.
- [Wireshark](https://www.wireshark.org/) — Permette di confrontare il traffico della propria sessione prima e dopo l’ingresso di un ospite. Tenere private le acquisizioni.

## 2. Gestione di una sola mappa

- [Level Name Reference](https://github.com/BLCM/BLCMods/wiki/Level-Name-Reference) — Nomi interni delle mappe da confrontare con i registri del server.
- [Quick Startup](https://bl-sdk.github.io/willow2-mod-db/mods/quick-startup/) — Esempio di caricamento automatico del personaggio per il client.
- [Better Spawns](https://github.com/juso40/bl2sdk_Mods/blob/master/BSABT/betterspawns.py) — Esempio archiviato di riconoscimento della mappa e gestione del punto di rientro.
- [Alt Use Fast Travel](https://bl-sdk.github.io/willow2-mod-db/mods/altusefasttravel/) — Esempio di selezione delle stazioni. Il profilo del dedicato mantiene i viaggi bloccati.
- [BLMapEditor](https://github.com/juso40/BLMapEditor) — Editor sperimentale per prove separate su una copia di test.

## 3. Mod e codice per Borderlands 2

- [Borderlands Python SDK](https://bl-sdk.github.io/willow2-mod-db/) — Istruzioni, domande frequenti e catalogo delle mod.
- [SDK Developer Docs](https://bl-sdk.github.io/developing/getting_started/) — Preparazione dell’ambiente di sviluppo e uso della console Python.
- [Willow2 Mod Manager](https://github.com/bl-sdk/willow2-mod-manager) — Sorgenti del gestore delle mod. Il server verifica l’archivio della versione `v3.8` indicata nella guida Windows.
- [BL SDK su GitHub](https://github.com/bl-sdk) — Progetti e segnalazioni degli sviluppatori dell’SDK.
- [BLCMods](https://github.com/BLCM/BLCMods) — Raccolta di esempi della comunità per Borderlands.
- [BL2 SDK Mods di juso](https://github.com/juso40/bl2sdk_Mods) — Archivio di implementazioni precedenti da confrontare con l’SDK attuale.

## 4. Architettura di Unreal Engine 3

Le guide di Epic descrivono UE3 e UDK. Ogni opzione va verificata in Borderlands 2. Per il server Windows non occorre installare UDK.

- [Client Server Model](https://docs.unrealengine.com/udk/Three/ClientServerModel.html) — Differenze tra una partita ospitata da un giocatore e un dedicato.
- [Networking Overview](https://docs.unrealengine.com/udk/Three/NetworkingOverview.html) — Ruoli di `WorldInfo.NetMode` e `GameInfo` nella partita.
- [Command Line Arguments](https://docs.unrealengine.com/udk/Three/CommandLineArguments.html) — Parametri di avvio per mappe e server in UDK.
- [Online Subsystem Steamworks](https://docs.unrealengine.com/udk/Three/OnlineSubsystemSteamworks.html) — Come UDK gestiva la ricerca LAN e la pubblicazione online.
- [Archivio ufficiale UE3](https://docs.unrealengine.com/udk/Main/) — Indice delle guide di Epic su UnrealScript, classi del motore e livelli.

## 5. Sincronizzazione tra server e giocatori

Per la prova degli spari confrontare gli eventi registrati sul server con quello che vede l’ospite. Le [note tecniche](NOTE-TECNICHE.md) riportano le misure già raccolte.

- [Networking & Replication](https://docs.unrealengine.com/udk/Three/ReplicationHome.html) — Indice dei meccanismi di rete e sincronizzazione.
- [Game State Replication](https://docs.unrealengine.com/udk/Three/GameStateReplication.html) — Come il server sceglie quali aggiornamenti inviare ai giocatori.
- [Replication Roles](https://docs.unrealengine.com/udk/Three/ReplicationRoles.html) — Quale istanza controlla lo stato di un oggetto e quali ne ricevono una copia.
- [Packages and Networking](https://docs.unrealengine.com/udk/Three/PackagesAndNetworking.html) — Caricamento dei pacchetti della mappa sul server e sui client.

## 6. Strumenti di sviluppo

- [Visual Studio Code](https://code.visualstudio.com/) — Editor per script e configurazioni.
- [Python](https://www.python.org/) — Interprete e documentazione per i test e l’analisi dei registri.
- [Git](https://git-scm.com/) — Gestione delle versioni dei sorgenti e confronto tra modifiche.
- [Visual Studio Community](https://visualstudio.microsoft.com/it/vs/community/) — Ambiente per eventuali componenti C++ per Windows.
