<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img alt="Chainhome" src="docs/images/logo-light.svg" width="340">
  </picture>
</p>

<p align="center">
  <strong>La provincia di Alessandria in tempo reale, in una sola pagina.</strong><br>
  Meteo, fiumi, strade, treni, corrente e allerte, da oltre 70 fonti pubbliche. Sul tuo server, a casa tua.
</p>

<p align="center">
  <a href="https://github.com/mmesenasco/chainhome/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/mmesenasco/chainhome/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licenza: Apache 2.0" src="https://img.shields.io/badge/licenza-Apache%202.0-blue"></a>
  <img alt="Python 3.12 o più recente" src="https://img.shields.io/badge/python-3.12%2B-3776ab">
  <img alt="Docker: amd64" src="https://img.shields.io/badge/docker-amd64-2496ed">
</p>

<p align="center">
  <a href="#avvio-rapido">Avvio rapido</a> ·
  <a href="#che-cosa-vedi">Che cosa vedi</a> ·
  <a href="#uno-sguardo-dentro">Uno sguardo dentro</a> ·
  <a href="#da-dove-vengono-i-dati">I dati</a> ·
  <a href="docs/guide.md">Guida tecnica (in inglese)</a>
</p>

![La pagina Adesso: a sinistra i fatti più importanti, al centro la mappa con pioggia e treni, a destra strade, treni, allerte e fiumi](docs/images/adesso.jpg)

Piove forte sull'Appennino: la Scrivia sta salendo? La A7 è aperta? Il treno per Genova è in ritardo? A Novi è andata via la corrente o solo a casa mia?

Le risposte esistono già, sparse su decine di siti diversi. **Chainhome le mette insieme** su una mappa sola, da Casale ad Acqui, da Valenza a Novi e Tortona, e ti dice per prime le cose che contano.

## Perché usarlo

- **Prima ciò che conta.** Al massimo dieci fatti, ordinati per gravità e distanza da casa. Il resto è a un clic.
- **Guarda oltre il confine.** Il maltempo arriva dalla Liguria, le code da Milano: la mappa copre tutto il Nord-Ovest.
- **Dice che cosa è cambiato.** Nell'ultima ora, o nelle ultime 3, 12 e 24: che cosa è nuovo, che cosa peggiora, che cosa è finito.
- **Mostra le prove.** Ogni situazione elenca le fonti a favore e contro, con l'ora. Se una fonte tace, lo scrive: il silenzio non vuol dire che va tutto bene.
- **Ti avvisa sul telefono.** Solo se la cosa riguarda casa tua, attraverso Home Assistant.
- **È tuo.** Gira sul tuo server, senza account e senza pubblicità. Lo storico resta lì.

## Che cosa vedi

| | |
|---|---|
| **Fiumi** | Po, Tanaro, Bormida, Scrivia, Orba, Curone e Belbo, con le soglie di allerta di Arpa Piemonte |
| **Meteo** | Radar della pioggia, fulmini, nebbia e previsioni. Entro 40 km da Alessandria: 39 pluviometri, 34 termometri, 22 anemometri |
| **Strade** | A7, A21, A26 e statali: incidenti, code, chiusure. Oltre 300 telecamere autostradali nel Nord-Ovest, 27 entro 40 km da Alessandria |
| **Treni** | Ritardi, cancellazioni e posizione stimata sulle linee per Genova, Torino, Milano e Piacenza |
| **Corrente e Internet** | Guasti elettrici comune per comune, stato delle reti e dei servizi online |
| **Terra e aria** | Terremoti, frane, incendi, qualità dell'aria, stabilimenti a rischio |
| **Dal satellite** | La provincia vista da Sentinel e Landsat, con la data di ogni passaggio e il confronto fra due immagini |
| **Ogni giorno** | Prezzi dei carburanti, colonnine di ricarica, notizie locali, scioperi |

## Uno sguardo dentro

<table>
  <tr>
    <td width="50%"><img alt="I fiumi della provincia con il livello di ciascuno" src="docs/images/fiumi.jpg"><br><strong>I fiumi, uno per uno.</strong> Il livello adesso, se sale e quanto manca alla soglia.</td>
    <td width="50%"><img alt="Le frecce del vento sull'Appennino, in rosso le raffiche forti" src="docs/images/vento.jpg"><br><strong>Il vento misurato.</strong> Una freccia per ogni stazione, in rosso le raffiche forti.</td>
  </tr>
  <tr>
    <td width="50%"><img alt="Le autostrade intorno ad Alessandria con i problemi del momento" src="docs/images/strade.jpg"><br><strong>Le strade.</strong> Autostrada per autostrada, che cosa succede e in quale tratto.</td>
    <td width="50%"><img alt="La provincia vista dal satellite Sentinel-2 con la data del passaggio" src="docs/images/satellite.jpg"><br><strong>La provincia dallo spazio.</strong> Con la data, e quanto era coperto dalle nubi.</td>
  </tr>
  <tr>
    <td width="50%"><img alt="L'elenco di ciò che è cambiato nelle ultime tre ore, accanto alle temperature" src="docs/images/cambiamenti.jpg"><br><strong>Che cosa è cambiato.</strong> Nuovo, peggiorato, migliorato, finito.</td>
    <td width="50%"><img alt="Un percorso guidato sul meteo, con il radar della pioggia" src="docs/images/percorsi.jpg"><br><strong>Percorsi guidati.</strong> Un tema alla volta, per chi non vuole scegliere fra mille livelli.</td>
  </tr>
</table>

<sub>Immagini del 1° gennaio 2027, con dati veri. La striscia delle telecamere è stata tolta: le riprese sono dei gestori.</sub>

## Avvio rapido

Ti serve Docker su un computer x86-64 sempre acceso.

```bash
git clone https://github.com/mmesenasco/chainhome.git
cd chainhome
docker compose -f deploy/compose.yml up -d
```

Apri `http://INDIRIZZO-DEL-SERVER:8095/desk`. Le fonti si riempiono in pochi minuti. Poi:

1. **Imposta casa tua** in *Impostazioni*: distanze e avvisi partono da lì. All'inizio è il centro di Tortona.
2. **Controlla le fonti** nella pagina *Fonti*: quelle con un problema sono in cima, con la spiegazione.
3. **Aggiungi le chiavi gratuite** che ti interessano: tempi di percorrenza, rete elettrica, la tua stazione meteo. Senza chiavi funziona quasi tutto.

Con **Portainer** o Docker Swarm usa [`deploy/stack.yml`](deploy/stack.yml).

> [!IMPORTANT]
> Non c'è una password di accesso. Tienilo nella rete di casa o dietro una VPN, mai aperto su Internet.

## Da dove vengono i dati

Arpa Piemonte, Arpa Lombardia, Arpae e Regione Liguria, ItaliaMeteo, Protezione Civile, INGV, RFI, CCISS, i gestori delle autostrade, e-distribuzione, NASA, Copernicus e molti altri. L'[elenco completo](docs/guide.md#sources) dice per ognuno che cosa dà, ogni quanto e con quale ritardo.

- Ogni fonte è interrogata con misura, entro i suoi limiti.
- Le immagini delle telecamere arrivano direttamente dai gestori e non vengono salvate.
- I dati restano di chi li pubblica, con le sue condizioni.

## Da sapere

Chainhome è un progetto personale. Non è un servizio della Provincia di Alessandria né di un altro ente.

**È un aiuto, non un sistema di sicurezza.** I dati possono essere in ritardo, incompleti o sbagliati. In caso di emergenza segui IT-alert e la Protezione Civile, e chiama il **112**.

## Partecipa

Conosci una fonte pubblica sulla provincia che manca? Hai trovato un errore? [Apri una segnalazione](https://github.com/mmesenasco/chainhome/issues). Per il codice parti dalla [guida tecnica](docs/guide.md#development).

Il nome viene da [Chain Home](https://it.wikipedia.org/wiki/Chain_Home), la rete di radar che nel 1940 dava l'allarme per tempo.

## Licenza

Codice [Apache 2.0](LICENSE). I componenti di terzi sono in [NOTICE](NOTICE).
