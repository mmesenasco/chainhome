<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img alt="Chainhome" src="docs/images/logo-light.svg" width="340">
  </picture>
</p>

<p align="center">
  <strong>La situazione in provincia di Alessandria e nel Nord-Ovest, in tempo reale.</strong><br>
  Meteo, fiumi, strade, ferrovie, energia e allerte da oltre 70 fonti pubbliche, in un'unica applicazione installata sul proprio server.
</p>

<p align="center">
  <a href="https://github.com/mmesenasco/chainhome/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/mmesenasco/chainhome/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licenza: Apache 2.0" src="https://img.shields.io/badge/licenza-Apache%202.0-blue"></a>
  <img alt="Python 3.12 o più recente" src="https://img.shields.io/badge/python-3.12%2B-3776ab">
  <img alt="Docker: amd64" src="https://img.shields.io/badge/docker-amd64-2496ed">
</p>

<p align="center">
  <a href="#funzionalità">Funzionalità</a> ·
  <a href="#contenuti">Contenuti</a> ·
  <a href="#schermate">Schermate</a> ·
  <a href="#installazione">Installazione</a> ·
  <a href="#fonti-dei-dati">Fonti</a> ·
  <a href="docs/guide.md">Guida tecnica (in inglese)</a>
</p>

![La Situation room: a sinistra gli eventi da guardare, al centro la mappa con la pioggia, a destra ciò che è cambiato, il meteo e lo stato delle autostrade](docs/images/situation-room.jpg)

Le informazioni su ciò che accade nel territorio sono pubbliche, ma distribuite tra decine di siti: Arpa, Protezione Civile, gestori autostradali, ferrovie, distributori di energia. Chainhome le raccoglie su un'unica mappa, le mette in relazione tra loro e segnala per prime quelle rilevanti per chi abita in zona.

## Funzionalità

- **Situation room.** La pagina principale di lavoro: eventi in corso, mappa, indicatori per tema e telecamere. I dati vengono riletti ogni minuto.
- **Eventi in ordine di rilevanza.** L'ordine tiene conto di gravità, persone coinvolte e distanza da casa. I casi isolati, come un singolo treno in ritardo, restano fuori dall'elenco.
- **Confronto nel tempo.** Che cosa è nuovo, peggiorato, migliorato o concluso nell'ultima ora o nelle ultime 3, 12 e 24 ore. È possibile tornare a un'ora precedente della giornata.
- **Schede complete.** Per ogni evento: dettagli, fonti che lo confermano, telecamera più vicina, condizioni meteo e altri eventi nei dintorni.
- **Trasparenza sulle fonti.** Ogni dato riporta provenienza e orario. Una fonte che non risponde viene segnalata, perché l'assenza di notizie non equivale all'assenza di problemi.
- **Avvisi.** Notifiche sul telefono tramite Home Assistant, limitate a ciò che riguarda la propria abitazione.
- **Controllo dei dati.** Nessun account e nessuna pubblicità. L'archivio storico resta sul proprio server.

## Contenuti

| Tema | Che cosa comprende |
|---|---|
| **Fiumi** | Livelli di Po, Tanaro, Bormida, Scrivia, Orba, Curone e Belbo rispetto alle soglie di allerta, più i corsi d'acqua di Liguria, Lombardia ed Emilia |
| **Meteo** | Radar della pioggia, fulmini, nebbia, vento e previsioni. Oltre 100 sensori tra pluviometri, termometri e anemometri entro 40 km da Alessandria |
| **Strade** | Incidenti, code, chiusure e lavori, autostrada per autostrada. Oltre 300 telecamere nel Nord-Ovest |
| **Ferrovie** | Linee in difficoltà, interruzioni, ritardi e posizione stimata dei treni |
| **Energia e reti** | Guasti elettrici per comune, rete elettrica nazionale, stato di Internet e dei principali servizi online |
| **Territorio** | Terremoti, frane, incendi, qualità dell'aria, zone allagabili, stabilimenti a rischio |
| **Satelliti** | Immagini Sentinel, Landsat e Meteosat con la data del passaggio e il confronto tra due immagini |
| **Utilità** | Prezzi dei carburanti, colonnine di ricarica, notizie locali, scioperi |

## Schermate

<table>
  <tr>
    <td width="50%"><img alt="L'elenco delle autostrade con il cartello di ciascuna e gli eventi aperti sulla A4" src="docs/images/strade.jpg"><br><strong>Autostrade.</strong> Lo stato di ciascuna, con i relativi eventi sulla mappa.</td>
    <td width="50%"><img alt="La scheda di un incidente con i dettagli, il meteo e gli altri eventi vicini" src="docs/images/evento.jpg"><br><strong>Scheda di un evento.</strong> Dettagli, precedenti nello stesso punto e contesto.</td>
  </tr>
  <tr>
    <td width="50%"><img alt="I livelli dei fiumi rispetto alle soglie, con le zone allagabili in colore" src="docs/images/fiumi.jpg"><br><strong>Fiumi.</strong> Livelli, soglie di allerta e zone allagabili.</td>
    <td width="50%"><img alt="Il vento previsto sul Nord-Ovest, con i colori che ne indicano la forza" src="docs/images/vento.jpg"><br><strong>Vento.</strong> Previsione animata e scelta dei livelli da mostrare.</td>
  </tr>
  <tr>
    <td width="50%"><img alt="L'elenco di ciò che è cambiato nelle ultime tre ore, accanto alle temperature" src="docs/images/cambiamenti.jpg"><br><strong>Cosa è cambiato.</strong> Le novità delle ultime ore, con le temperature misurate.</td>
    <td width="50%"><img alt="La provincia ripresa dal satellite Sentinel-2, con la data del passaggio" src="docs/images/satellite.jpg"><br><strong>Immagini satellitari.</strong> Il territorio ripreso da Sentinel-2, con la data del passaggio.</td>
  </tr>
  <tr>
    <td width="50%"><img alt="La pagina iniziale con gli eventi da tenere d'occhio e i nove temi" src="docs/images/pagina-principale.jpg"><br><strong>Pagina iniziale.</strong> Gli eventi da tenere d'occhio e un riepilogo per tema.</td>
    <td width="50%"><img alt="Il percorso guidato sui viaggi, con la tabella delle autostrade" src="docs/images/percorsi.jpg"><br><strong>Percorsi guidati.</strong> Un tema alla volta, un passo alla volta.</td>
  </tr>
</table>

<sub>Schermate del 2 gennaio 2027 con dati reali. Le riprese delle telecamere, di proprietà dei gestori, sono state escluse.</sub>

## Installazione

È necessario Docker su un computer x86-64 sempre acceso.

```bash
git clone https://github.com/mmesenasco/chainhome.git
cd chainhome
docker compose -f deploy/compose.yml up -d
```

L'applicazione risponde all'indirizzo `http://INDIRIZZO-DEL-SERVER:8095`. Le fonti si popolano in pochi minuti. Configurazione iniziale:

1. **Posizione di casa**, nella pagina *Impostazioni*: è il riferimento per distanze e avvisi. Il valore predefinito è il centro di Tortona.
2. **Verifica delle fonti**, nella pagina *Fonti*: quelle con un problema compaiono in cima, con la spiegazione.
3. **Chiavi gratuite**, facoltative: abilitano tempi di percorrenza, dati della rete elettrica e la propria stazione meteo. La maggior parte delle funzioni è disponibile senza chiavi.

Per **Portainer** e Docker Swarm è disponibile [`deploy/stack.yml`](deploy/stack.yml).

> [!IMPORTANT]
> L'applicazione non prevede un accesso con password. Va mantenuta nella rete domestica o dietro una VPN e non deve essere esposta su Internet.

## Fonti dei dati

Tra le fonti principali: Arpa Piemonte, Arpa Lombardia, Arpae, Regione Liguria, ItaliaMeteo, Protezione Civile, INGV, RFI, CCISS, gestori autostradali, e-distribuzione, NASA e Copernicus. L'[elenco completo](docs/guide.md#sources) riporta per ciascuna contenuti, frequenza di aggiornamento e ritardo.

- Le fonti sono interrogate entro i limiti previsti da ciascun gestore.
- Le immagini delle telecamere arrivano direttamente dai gestori e non vengono archiviate.
- I dati restano di proprietà di chi li pubblica, alle rispettive condizioni d'uso.

## Avvertenze

Chainhome è un progetto personale e indipendente, non collegato alla Provincia di Alessandria né ad altri enti.

**Non è un sistema di sicurezza.** I dati possono essere in ritardo, incompleti o errati. In caso di emergenza fare riferimento a IT-alert e alla Protezione Civile e chiamare il **112**.

## Contribuire

Segnalazioni di errori e proposte di nuove fonti pubbliche sul territorio sono benvenute nella pagina delle [segnalazioni](https://github.com/mmesenasco/chainhome/issues). Per lo sviluppo si parte dalla [guida tecnica](docs/guide.md#development).

Il nome riprende [Chain Home](https://it.wikipedia.org/wiki/Chain_Home), la rete radar britannica di allerta precoce della Seconda guerra mondiale.

## Licenza

Codice [Apache 2.0](LICENSE). I componenti di terzi sono in [NOTICE](NOTICE).
