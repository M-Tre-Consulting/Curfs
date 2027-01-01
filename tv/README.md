# Curfs TV

Versione minimale di Curfs per le TV Hisense con **VIDAA OS**, usata col telecomando: libreria,
serie con scelta di stagione ed episodio, film che partono con OK, rimozione dalla libreria e
catalogo completo del server. Riprende da dove eri rimasto e propone l'episodio successivo.

Su VIDAA le app sono **web app** (HTML/CSS/JavaScript nel browser della TV, Chromium 111 sul
modello provato). Questa non usa framework né build: i file in `app/` sono già quelli serviti.

## Come funziona

- **L'app sta sul server**, non sulla TV: la TV ha solo un riquadro nel launcher che apre
  l'indirizzo del server. Aggiornare l'app = ricopiare `app/` (`deploy.sh`).
- **Stesso server di Curfs** (nginx con elenchi JSON e richieste Range), con un ingresso in più
  solo per la rete di casa e senza password: vedi `server/nginx-curfs-tv.conf`. L'app legge il
  catalogo da `/media/` e lo ricostruisce con le stesse regole di Curfs (`app/js/catalog.js`).
- **Profili** (obbligatori): all'avvio "Chi guarda?" con i profili creati da Curfs su iPhone o Mac
  (nome e foto); la TV non li crea né li modifica, scrive solo libreria e minutaggio
  (`.curfs/profiles/<id>/library.json` e `progress.json`), condivisi con gli altri dispositivi. Si cambia profilo
  dal tasto in fondo alla barra a sinistra. Senza profili sul server, la TV chiede di crearne uno dal telefono.
  Libreria e minutaggio salvati sulla TV prima dei profili si cancellano alla prima scelta.
- Copia locale (localStorage) di libreria e minutaggio per aprire subito. Niente download: una
  web app non può salvare video sulla TV, e in casa lo streaming dal server è equivalente.
- **Locandine**: copertine accanto ai video sul server (`poster.jpg`, `<film>-poster.jpg`, come
  Curfs), altrimenti Wikipedia → IMDb (tramite il proxy `/imdb/` di nginx, facoltativo) → iTunes.
- **Lingua**: quella della TV (italiano, inglese, spagnolo, francese, tedesco; le altre in
  inglese), come Curfs su iPhone e Mac. Testi in `app/js/i18n.js`, con il testo italiano come chiave.
- **Sottotitoli**: spenti di partenza, si accendono nel player da *Audio › Sottotitoli*. Il browser
  della TV non legge quelli dentro i file mp4: li estrae il server (`server/curfs-ai.py`, `/ai/subs`,
  ~2 s a film e poi in cache). Serve quel servizio, ma **non** la chiave Gemini.

## Telecomando

Frecce per muoversi, OK per scegliere, Indietro per tornare (dalla Libreria chiude l'app).
Libreria e Server (il catalogo, "Cerca" su iPhone e Mac) stanno nella barra a sinistra: destra
(o OK) apre la sezione ed entra nel contenuto, sinistra dal bordo del contenuto torna sulla
sezione aperta. Nella scheda di una serie le stagioni sono in colonna a sinistra: su/giù mostra
subito gli episodi della stagione evidenziata, destra entra negli episodi (sull'ultimo guardato),
sinistra torna sulla stagione.
Nel player (`app/js/player.js`):
- **← →** avanti/indietro: i tocchi ravvicinati si sommano, **tenendo premuto accelera** (10 s,
  poi 30, 60, 2 min a passo). Il salto parte quando ti fermi; intanto la barra e il riquadro al
  centro mostrano dove arrivi (OK salta subito, Indietro annulla). Avanti/indietro veloce del
  telecomando: stessa cosa a passi da 30 s. **Tasti numerici**: 1-9 = 10%-90%, 0 = dall'inizio.
- **OK** pausa/play; **↓/↑** apre la fila dei comandi: pausa, episodio precedente, **prossimo
  episodio**, dall'inizio, elenco episodi, audio (traccia o sottotitoli), opzioni (velocità, sigla saltata da sola).
  Anche CH+/CH− (o i tasti traccia successiva/precedente) cambiano episodio.
- **Salta intro**: quando parte la sigla compare il tasto, OK la salta. Ai titoli di coda (o negli
  ultimi 20 s) la cartolina del prossimo episodio con 10 s di conto alla rovescia: OK subito,
  Indietro per restare sui titoli. In alto l'ora e quando finisce l'episodio.
- **Indietro** chiude, nell'ordine: il salto in corso, il pannello aperto, la fila dei comandi, il player.

## Sigla e titoli di coda (sul server)

La TV non può analizzare i video, il server sì: `server/curfs-intro.py` è lo stesso
riconoscimento di Curfs su iPhone/Mac (impronta audio + conferma coi fotogrammi), in Python con
ffmpeg e numpy (`apt install python3-numpy`, ≥ 2.0). Scrive `.curfs/intro.json` nella cartella
dei video, che la TV (e iPhone/Mac per lo streaming) leggono. Impronte in cache in
`~/.cache/curfs-intro`: si ricalcola solo ciò che è nuovo o cambiato. Su un Raspberry Pi 4 ci
vogliono 2-5 minuti a episodio la prima volta, per questo gira di notte. Un solo cron, ogni minuto:

    * * * * * nice -n 19 ionice -c3 python3 curfs-intro.py CARTELLA_VIDEO --tick

`--tick` (lock in `/tmp/curfs-intro.lock`, se c'è già un'analisi esce subito):
- all'orario scelto nell'app (iPhone/Mac, *Fonte remota › Sigla sul server*; file
  `.curfs/intro-settings.json` `{"time": "HH:MM", "nightly": true}`, ora del server, di partenza
  mezzanotte) lancia `curfs-faststart.sh` (accanto allo script, `--faststart` per cambiarlo) e
  l'analisi di tutto ciò che è nuovo o cambiato; se a quell'ora era occupato recupera entro 6 ore;
- "Analizza ora" dall'app (`.curfs/intro-requests/<id>.json`, `{"paths": [...], "force": bool}` o
  `{"all": true}`): parte entro un minuto, e se c'è già un'analisi in corso le richieste passano in
  testa alla sua coda;
- ogni 10 minuti i risultati dei dispositivi (come `--merge-only`);
- scrive `.curfs/intro-status.json` (in corso, coda, ultima notturna) che l'app mostra.

iPhone e Mac mandano al server l'analisi degli episodi scaricati (`.curfs/intro-devices/`, solo
se il file ha la stessa dimensione di quello sul server): il server la usa al posto della sua e la
TV la vede entro 10 minuti. Sul dispositivo l'analisi locale vince sempre.

## "Ehi Siri, avvia … su Curfs" (facoltativo)

Da iPhone o HomePod: la TV si accende, si apre Curfs e parte il titolo da dove il profilo era rimasto
("avvia Dune con Anna su Curfs"; senza nome vale il profilo attivo sull'iPhone). L'app lascia la
richiesta in `.curfs/play.json`, `server/curfs-siri.py` comanda la TV, `app/js/remote.js` la esegue.

- Serve [vidaa-control](https://github.com/tombabolewski/vidaa-control) (`pip install "vidaa-control"` in un
  venv accanto allo script) e il servizio `server/curfs-siri.service` con indirizzo e MAC della TV.
- Abbinamento, una volta sola e con la TV accesa: `curfs-siri.py --pair` e il codice sullo schermo.

**Senza iPhone, dall'HomePod**: `server/curfs-casa.py` (`pip install HAP-python`, servizio
`server/curfs-casa.service`) aggiunge all'app Casa un accessorio con un interruttore per ogni titolo, anche
"con" ogni profilo: "Ehi Siri, accendi Dune con Anna". Il codice per aggiungerlo a Casa è nel log del servizio.

## Curfs AI nel player (facoltativo)

In pausa, accanto al titolo, una riga scritta da Gemini su quel momento preciso (con emoji e un
colore). La TV chiede a `server/curfs-ai.py`, che raccoglie trama e cast (TVmaze, Wikipedia),
sottotitoli, audio degli ultimi minuti e qualche fotogramma del file, e chiama Gemini Flash. Una
frase copre 10 minuti di video: le pause dentro quel tratto la rimostrano senza chiamare di nuovo.

- Chiave gratuita da https://aistudio.google.com/apikey in `~/.config/curfs-ai/.env`
  (`GEMINI_API_KEY=...`, facoltativi `GEMINI_MODELS=` e `CURFS_AI_THINKING=`), mai nella repo.
- Servizio: `server/curfs-ai.service` in `/etc/systemd/system/` (Python 3 + ffmpeg, nient'altro),
  e il blocco `location /ai/` di `server/nginx-curfs-tv.conf`. Senza chiave o senza servizio la
  riga semplicemente non compare.

## Installazione

1. **Server**: copia `server/nginx-curfs-tv.conf` tra i siti di nginx sostituendo `LAN_IP`,
   `LAN_SUBNET`, `APP_ROOT`, `MEDIA_ROOT`; apri la porta 8092 solo per la rete locale. Per i
   profili, nel sito con la password usato da iPhone/Mac aggiungi il blocco di
   `server/nginx-curfs-profiles.conf` dentro `location /`.
2. **App**: `CURFS_TV_TARGET=utente@server:/percorso/curfs-tv ./deploy.sh`.
3. **Riquadro sulla TV**: VIDAA non permette di installare app proprie dal menu. Si può fare con
   [Sidee](https://github.com/gridoe/Sidee), che usa il canale di rete dell'app ufficiale Hisense
   per il telefono (abbinamento con un PIN mostrato sulla TV) e registra un riquadro con nome,
   indirizzo e icona: `client.pair(...)` e poi `client.add_tile(sessione, "curfstv", "Curfs",
   "http://<server>:8092/", "http://<server>:8092/icon.png")`. Il riquadro resta anche dopo i
   riavvii. Provato su VIDAA 9 (firmware V0010.09.09A.P0930).

## Video che partono subito

Gli mp4 con l'indice (`moov`) in fondo costringono il player a leggere la fine del file prima di
partire: sulla TV in Wi-Fi erano ~7 secondi. `server/faststart.sh CARTELLA` lo sposta all'inizio
senza ricodificare (ffmpeg `-c copy`), un file alla volta, verificando durata e tracce prima di
sostituire l'originale. Si può mettere in un cron per i video nuovi.
