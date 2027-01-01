# Curfs

App SwiftUI/SwiftData: media player personale (solo per i dispositivi del proprietario, non
destinata all'App Store), con due target nello stesso progetto Xcode — **Curfs** per iPhone e
**CurfsMac** per Mac (vedi sezione dedicata più sotto). Importa video da Files, riconosce
automaticamente stagioni/episodi dai nomi di cartelle/file, li organizza in Film/Serie, tiene
traccia dell'avanzamento, e li riproduce con AVFoundation/AVKit (Liquid Glass, tema viola scuro
immersivo; su Mac il player usa i controlli nativi di AVKit invece del player custom touch).

**Ex nome:** il progetto si chiamava "Mediapple", rinominato in "Curfs" il 2026-08-20 (cartella,
progetto Xcode, target, scheme, tipi Swift). Il **bundle identifier è rimasto**
`com.nicoloperri.Mediapple` di proposito, per non perdere libreria/progressi/cache già presenti
sul dispositivo reale al prossimo reinstall (iOS tratterebbe un bundle ID diverso come app nuova).
Diventerà `it.mtreconsulting.curfs` (iOS e Mac, un'unica scheda App Store) solo al passaggio
all'account Apple Developer della società, non prima: vedi `brand/DISTRIBUZIONE.md` di m-tre-site.

## Vincoli

- **Locandine: due versioni** (dal 2026-10-01). Flag di compilazione `EXTRA_POSTERS`, impostato
  solo nelle configurazioni **Debug** e **Personale** del progetto: le build personali del
  proprietario (da Xcode) cercano le locandine con Wikipedia + IMDb + iTunes; in **Release** (archivio per App Store / Mac
  App Store) il codice Wikipedia/IMDb è escluso e resta solo iTunes, perché le condizioni d'uso di
  IMDb vietano l'estrazione di dati e le locandine di Wikipedia sono in fair use. Cache separate per
  le due versioni (`PosterFetcher`). L'informativa in `Branding.swift` segue lo stesso flag e
  rimanda a https://mtre-consulting.it/privacy/curfs (testo della versione store: se cambia,
  aggiornare anche la pagina nella repo m-tre-site). Non rimettere IMDb/Wikipedia fuori dal flag.
- **Requisiti store già a posto** (2026-10-01): `Curfs/PrivacyInfo.xcprivacy` (nessun tracciamento né
  dato raccolto; unica API con motivo obbligatorio: `UserDefaults`, CA92.1 — se si aggiungono date di
  file, spazio su disco, uptime ecc. va aggiornato) e `INFOPLIST_KEY_ITSAppUsesNonExemptEncryption =
  NO` in tutti e quattro i blocchi di build dei target (solo HTTPS di sistema, crittografia esente).

- **Configurazione `Personale`** (dal 2026-10-31) = copia di Release + `EXTRA_POSTERS`: è quella
  del Run di entrambi gli scheme, così da Xcode esce sempre la build ottimizzata con le locandine
  complete (Mac: universale). Il post-action "Copia in /Applications" dello scheme `CurfsMac`
  copia solo con `CONFIGURATION = Personale`: la Release del DMG e le Debug non toccano più l'app
  installata. Le configurazioni stanno in 3 blocchi del `.pbxproj` (progetto + 2 target): se si
  cambia un'impostazione di Release, va cambiata anche in Personale.
- iPhone reale del proprietario su **iOS 26.6**. Deployment target `IPHONEOS_DEPLOYMENT_TARGET =
  26.0` — necessario per le API Liquid Glass (`.glassEffect`, `GlassEffectContainer`,
  `.buttonStyle(.glass/.glassProminent)`). Non abbassarlo se si toccano quei file.
- Motore di riproduzione: **solo AVFoundation/AVKit nativo**, nessuna dipendenza esterna. Copre
  mp4/mov/m4v (H.264/HEVC/AAC). mkv/avi vengono importati ma potrebbero non riprodursi.
- Provisioning gratuito: l'app installata scade dopo 7 giorni senza account Developer a pagamento.
- Build/verifica rapida da terminale:
  `xcodebuild -project Curfs.xcodeproj -scheme Curfs -destination 'id=<simulator-id>' build`.
  **SourceKit mostra spesso diagnostiche fasulle e stale** ("Cannot find type X in scope",
  "unable to type-check in reasonable time") anche su build reali pulite: fidarsi solo
  dell'esito di `xcodebuild` (`** BUILD SUCCEEDED **`), non dell'indice dell'editor.

## Architettura

- `Models/` — `MediaItem` (SwiftData model: film o episodio, progresso, flag finito, ecc.),
  `ShowSummary` (raggruppamento non persistito degli episodi di una serie, calcolato al volo).
- `Support/` — import (`ImportEngine`, `ImportViewModel`, `FileNameParser`), storage
  (`LibraryStorage`, `LibraryMaintenance`), miniature (`ThumbnailGenerator`), e il riconoscimento
  di intro/titoli di coda (`AudioFingerprint`, `VideoMatchVerifier`, `FrameHasher`, `EpisodeFingerprint`, `FingerprintExtractor`,
  `FingerprintStorage`, `IntroCreditsAnalyzer`).
- `Player/` — `PlayerView` + `PlayerViewModel` (stato/logica), `PlayerControlsOverlay`,
  `PlayerGestureZones`, `OrientationController` + `AppDelegate` (rotazione forzata),
  `SkipIntroButton`, `NextEpisodePromptView`, `VideoPlayerLayerView`.
- `Remote/` — sezione Cerca / streaming da server remoto: `RemoteContentProvider` (protocollo +
  registry), `HTTPTreeProvider` (implementazione per server HTTP statico con elenchi JSON),
  `RemoteSourceConfig`/`RemoteSourceStore` (config persistita), `RemoteDownloadManager` (download
  offline).
- `Views/` — home con i Contenuti recenti (`LibraryHomeView`, `RecentTitleCard`), `SeriesDetailView`,
  card (`ShowCardView`, `MovieCardView`, `ContinueWatchingCard`, `EpisodeRowView`), `Views/Library/`
  (`ServerLibraryDrawer`: il cassetto della Libreria) e `Views/Search/` (`ServerLibraryView` = la
  Libreria del server, ex `SearchView`; `SearchResultCard`, `RemoteTitleActions`,
  `RemoteSourceSettingsView`, `DownloadsOverlay`).
- `Companion/` — Curfs AI (chat sul contenuto): `CompanionChat` (modello + contesto),
  `ContentInfoService` (TVmaze/Wikipedia), `DialogueReader` + `RemoteSubtitleReader` (sottotitoli
  degli ultimi minuti), `CompanionChatView`, `CompanionPickerView`.
- `Utilities/` — `AppBackground`, `ProgressLineView`, `PressableButtonStyle`, `ThumbnailImageView`,
  `TimeFormatter`, `CardGrid` (colonne delle griglie di card).

## App macOS (CurfsMac)

Secondo target nello stesso `Curfs.xcodeproj` (scheme `CurfsMac`), aggiunto il 2026-09-11: stessa
libreria/import/Cerca, ma pensata per Mac invece che riadattata da iPhone — niente rotazione,
player con i controlli nativi di AVKit invece del player custom touch. Solo per uso locale
dell'utente (non firmata per distribuzione, vedi sotto), build via
`xcodebuild -project Curfs.xcodeproj -scheme CurfsMac -destination 'platform=macOS' build`.

- **Come condivide il codice**: il progetto usa i "file system synchronized groups" di Xcode 16+
  (`PBXFileSystemSynchronizedRootGroup`) — non ci sono `PBXBuildFile`/`PBXFileReference` per
  ogni file, la cartella `Curfs/` è un unico gruppo sincronizzato collegato a **entrambi** i
  target. Un file aggiunto dentro `Curfs/` appartiene quindi automaticamente anche a `CurfsMac`,
  **a meno che non sia nella lista di eccezioni** (`PBXFileSystemSynchronizedBuildFileExceptionSet`
  nel `.pbxproj`, targettizzata su `CurfsMac`) che esclude i file iOS-only: `CurfsApp.swift`,
  `Player/AppDelegate.swift`, `Player/OrientationController.swift`,
  `Player/VideoPlayerLayerView.swift`, `Player/PlayerView.swift`,
  `Player/PlayerControlsOverlay.swift`, `Player/PlayerGestureZones.swift`. La cartella `CurfsMac/`
  è un secondo gruppo sincronizzato, collegato solo al target Mac.
  ⚠️ **Il gem Ruby `xcodeproj` non fa il round-trip pulito di questo formato** (un salvataggio
  senza modifiche ha già perso `validationLevel` e alterato dei commenti in un test) — il target
  è stato aggiunto editando `project.pbxproj` a mano (testato prima su una copia con
  `xcodebuild -list`/`build` prima di applicarlo al progetto vero). Per touccare di nuovo la
  struttura del progetto (nuovi target, ecc.): a mano o da Xcode stesso, non con quel gem.
- **Player Mac**: `CurfsMac/Player/MacVideoPlayerView.swift` (`NSViewRepresentable` su
  `AVPlayerView`) + `MacPlayerView.swift`, invece di `VideoPlayerLayerView`/
  `PlayerControlsOverlay`/`PlayerGestureZones`. Scelta deliberata: `AVPlayerView` dà scrubber,
  fullscreen, menu velocità/audio/sottotitoli già pronti. Il suo Picture-in-Picture è **spento**:
  quello di sistema si aggancia sempre a un angolo e l'utente vuole il video esattamente dove lo
  lascia. Al suo posto `CurfsMac/Player/MacMiniPlayer.swift` (tasto nella barra del player, ⇧⌘P):
  `NSPanel` `.floating` non attivante, su tutte le scrivanie e sopra le app a schermo intero,
  `contentAspectRatio` = proporzioni del video, posizione/grandezza ricordate
  (`setFrameAutosaveName`), trascinabile dalla striscia in alto (`WindowDragGesture`, sul video i clic
  vanno ai controlli). Stesso `PlayerViewModel`: "Torna alla finestra" lo riapre da `RootTabView`
  (`MacPlayerView(resuming:)`), la X fa `vm.stop()`. In modalità compatta `MacVideoPlayerView` non
  installa i tasti A/D (il monitor locale ruberebbe le lettere scritte altrove nell'app) né nasconde
  il cursore.
  `PlayerViewModel` resta **condiviso** (progresso, salta-intro, prossimo episodio): solo
  `toggleOrientation()`/`resetOrientation()` e `activate/deactivateAudioSession()` sono dentro
  `#if os(iOS)` (rotazione e `AVAudioSession` non esistono su macOS).
- **Fix cross-platform emersi buildando il target Mac** (bug latenti anche per iOS, non solo
  differenze di piattaforma):
  - `ThumbnailGenerator`/`ThumbnailImageView` usavano `UIImage` — riscritti su `CGImage`/ImageIO
    (`CGImageDestination`/`CGImageSourceCreateWithURL`), cross-platform, stessa resa visiva.
  - `Color(.secondarySystemBackground)` (basato su `UIColor`, non esiste su Mac) → RGB espliciti.
  - `PressableButtonStyle` viveva dentro `Player/PlayerControlsOverlay.swift` (file iOS-only,
    escluso dal target Mac) ma era usata da `LibraryHomeView`/`SearchView`: build Mac falliva con
    "cannot find PressableButtonStyle in scope". Spostata in `Utilities/` dove appartiene
    davvero.
  - `.topBarTrailing` → `.primaryAction` (cross-platform), `.navigationBarTitleDisplayMode`/
    `.searchable(placement: .navigationBarDrawer)`/`.keyboardType`/`.textInputAutocapitalization`
    dentro `#if os(iOS)` (non esistono su Mac). `.fullScreenCover` (solo iOS) → `#if os(iOS)
    fullScreenCover #else sheet #endif` nei 3 punti che aprono il player
    (`LibraryHomeView`/`SearchView`/`SeriesDetailView`).
  - ⚠️ **`Menu` con `Button` che mutano uno `@State` che ridisegna lo stesso `Menu`**: su macOS
    l'NSMenu può restare bloccato aperto (non capita su iOS, dove UIKit gestisce i menu
    diversamente) — capitato con "Salva in:" (oggi in `SeriesDetailView`). Mitigato rimandando
    l'assegnazione allo `@State` con `Task { @MainActor in ... }` dentro l'azione del `Button`
    invece di farla sincrona. (La vecchia scheda di Cerca era uno sheet con una X di chiusura extra su Mac: dal 2026-10-13
    la scheda serie è una pagina in navigazione, il problema non si pone più.)
- **Barra in alto della finestra Mac** (2.3.3): aveva una fascia nera all'apertura che spariva
  al primo cambio di sezione e non tornava più (sfondo della toolbar mostrato/nascosto da
  SwiftUI a seconda della fase). Fix: `cleanWindowToolbar()` (`Utilities/WindowChrome.swift`,
  `toolbarBackgroundVisibility(.hidden, for: .windowToolbar)`, no-op su iOS) su Libreria/Cerca/
  scheda serie e sulla radice, più `.containerBackground(for: .window) { AppBackground() }` in
  `CurfsMacApp` così durante la dissolvenza tra sezioni non si vede il nero della finestra.
  Confermato dall'utente sull'app vera.
- **Icona**: l'asset catalog `AppIcon.appiconset` (condiviso) aveva già gli slot idiom "mac"
  (16→512, @1x/@2x) ma vuoti. Popolati da `icon-any.png` (quello iOS, quadrato pieno) ricomposto
  in stile Big Sur — margine, angoli arrotondati, ombra morbida — con uno script CoreGraphics
  ad hoc (non con Icon Composer), poi ridimensionato via `sips`.
- **Bundle ID separato**: `com.nicoloperri.CurfsMac` (a differenza di quello iOS, qui non serve
  continuità dati con nessuna installazione precedente).
- **Sandboxata** (dal 2026-09-30, obbligatoria per il Mac App Store — piano di pubblicazione in
  `brand/DISTRIBUZIONE.md` della repo m-tre-site, scheda Curfs): entitlement generati dalle build
  setting `ENABLE_APP_SANDBOX`, `ENABLE_OUTGOING_NETWORK_CONNECTIONS` (Cerca/streaming/locandine),
  `ENABLE_USER_SELECTED_FILES = readonly` (import da `fileImporter`, che copia i video nel
  container: nessun bookmark da conservare). Prima girava senza sandbox e salvava tutto nella home
  (`~/Documents/Library`, `~/Library/Application Support/default.store`/`Thumbnails`/`Downloads`,
  preferenze): `CurfsMac/Support/container-migration.plist` li sposta nel container
  (`~/Library/Containers/com.nicoloperri.CurfsMac/Data/`) al primo avvio sandboxato, una volta
  sola — verificato sul Mac dell'utente. Firma automatica con lo stesso team Apple dell'app iOS
  (development, non Developer ID): un `.dmg` distribuito ad altri fa comparire l'avviso Gatekeeper
  "sviluppatore non identificato" (tasto destro → Apri la prima volta) finché non c'è l'account
  Developer a pagamento.
- **Aggiornamenti** (dalla 2.4.2): `CurfsMac/Support/Updater.swift` (lo stesso file di MarkIt; Macus ha il suo) chiede all'avvio e ogni 6 ore a `mtre-consulting.it/aggiornamenti/curfs-mac` l'ultima versione (il sito prende l'ultima release con tag `-macos`). Se è più nuova, popup con **Apri l'App Store**, che porta alla pagina di Curfs sull'App Store (dalla 2.4.4; finché Curfs non è sullo store, a `/progetti/curfs` del sito: `appStore` in `Updates`, `CurfsMacApp.swift`). Niente download né installazione dentro l'app (deciso dall'utente il 2026-10-20: più semplice). Anche da *Curfs › Controlla aggiornamenti…*. Spento se l'app viene dall'App Store. Prova col sito in locale: lanciare con `-updateFeed http://localhost:3000`.
- **Download remoti**: `RemoteDownloadManager` (condiviso) funziona finché l'app Mac è aperta, ma
  non ha l'aggancio equivalente di `AppDelegate.application(_:handleEventsForBackgroundURLSession:)`
  usato su iOS per il risveglio da app terminata — concetto che su Mac non si applica allo stesso
  modo (l'app non viene sospesa/terminata dal sistema come su iOS).

## Home e Libreria (dal 2026-11-28)

Voluto dall'utente: la scheda **Cerca non esiste più** e la home non ha più le griglie Serie TV /
Film. Solo iPhone e Mac (la TV resta com'è).
- **Home = Contenuti recenti** (`LibraryHomeView`, `RecentTitle.build` in `Models/WatchHistory.swift`):
  serie/film guardati (per `lastPlayedAt`) o scaricati/importati (così si ritrovano offline), con
  simbolino scaricato / in parte / streaming (`DownloadStateBadge`). Le voci in streaming solo
  "aggiunte" e mai aperte non ci sono. Serie → la stessa `SeriesDetailView` di prima; film → parte.
  In alto: ✨, profilo, **ingranaggio delle impostazioni del server** (era in Cerca), +.
  Senza `EXTRA_POSTERS` (versione pubblica) `RootTabView.sections` non usa nemmeno la `TabView`:
  solo `LibraryHomeView` (niente barra in basso su iPhone né selettore in alto su Mac). Su Mac,
  cambiando scheda col portale aperto, `LibraryHomeView.onDisappear` → `closeInstantly()` (chiuso
  senza animazione); non su iPhone (un video a tutto schermo fa "sparire" la home).
- **Regola**: un episodio/film in streaming il cui file non c'è più sul server e che non è
  scaricato **non compare** (recenti e scheda serie). `Support/ServerAvailability` (stesso
  `ProfileServer.missingFiles`, nel dubbio presente) filtra subito; `removeMissingFromServer` poi
  lo toglie dal profilo. In `SeriesDetailView`, a catalogo letto, una voce solo-streaming assente dal
  catalogo sparisce. `ProfileSync.serverPath` ora ricava il percorso anche da voci salvate con un
  altro indirizzo dello stesso server (prima restavano per sempre, mai controllate).
- **Riprendi** (`ResumeLogic`, usato da `ShowSummary.nextToWatch`, `SeriesDetailView.nextToWatch`,
  recenti): l'ultimo episodio **toccato** (finito o no); se finito, il successivo in ordine. Come la
  TV (`continueTarget`/`resumeTarget`). Prima era "l'ultimo lasciato a metà": sul profilo di Susi
  (TV arrivata a S7E2, S1-S6 tolte dal Pi) l'iPhone riproponeva un episodio vecchio della S6.
- **Libreria del server = cassetto** (`Views/Library/ServerLibraryDrawer.swift`): pila di dispositivi
  (TV, cassa, tablet, portatile, telefono) in una linguetta di vetro sul bordo destro della home;
  tirata a sinistra (o toccata, o ⌘L) dalla pila si apre un **portale circolare** con un bordo di
  luce viola (maschera `Circle` centrata sulla pila, raggio che segue il dito con un'easing): dentro
  `ServerLibraryView` emerge dal nulla (scala 1,18→1, sfocatura 22→0, saturazione), i dispositivi
  cavalcano il bordo del portale a ventaglio e si dissolvono, la home si sfoca e arretra. Segue il
  dito, soglia 35% o scatto. **Fluidità**: niente `blur`/`saturation` su home o pagina (ridisegno
  a schermo intero a ogni fotogramma = lag visto sull'iPhone); `PortalPage` e `DevicePile` sono
  `Animatable` (sennò al rilascio SwiftUI interpola dritto alla fine e la coreografia si perde);
  il rilascio usa una curva quasi lineare con durata minima (`settleAnimation`, ~1 s da chiuso a
  aperto) perché la forma del movimento sta in `PortalMath`; `ServerLibraryView` non ha parametri
  (con delle closure si ricalcolava a ogni fotogramma). **4 fps a portale grande** (seconda metà):
  `.mask` sulla pagina col vetro + `blendMode(.plusLighter)` sul bordo (ricomposizione di tutto lo
  schermo) + bagliore interno con gradiente a tutto schermo. Ora `clipShape(PortalShape)`, anelli
  senza fusione in un `drawingGroup`, e su iPhone la pagina si monta invisibile 1,5 s dopo la home
  (catalogo e locandine già caricati quando la si tira). Non reintrodurre mask/blend/blur lì.
  Lo sfocato (voluto dall'utente) c'è, ma con **materiali di sistema** a raggio fisso di cui si anima
  solo l'opacità: `.ultraThinMaterial` sulla home che arretra, `.regularMaterial` sopra la pagina che
  svanisce mentre si mette a fuoco — ⚠️ bocciato ("nebbia bianca"): ora una sola fascia di
  `.ultraThinMaterial` appena dentro la cornice, sfumata da una maschera radiale (tre fasce di
  opacità diverse = "a scalini", bocciate), e cornice di "vetro" disegnata con anelli (corpo chiaro,
  riflesso che gira, filo scuro, filo colorato): `glassEffect` su una corona gigante non si vedeva.
  Titolo della pagina: "Libreria - Server" (5 lingue).
  ⚠️ **"App bloccata durante l'animazione"** (2026-11-28): non era un blocco del codice (rapporto di
  un SIGABRT mandato con `devicectl device process signal`: thread principale libero) ma il gesto
  annullato da iOS senza `onEnded` — la zona della pila smetteva di essere toccabile oltre il 2% e
  quella del bordo sinistro spariva a metà trascinamento ⇒ portale fermo a metà, nulla toccabile.
  Ora le zone restano attive finché `dragStart != nil` e un `@GestureState fingerDown` completa il
  portale se il gesto viene annullato. Tecnica utile: un'app "congelata" senza rapporto si fa
  fotografare con SIGABRT (`devicectl ... process signal --signal SIGABRT`), poi `copy from
  --domain-type systemCrashLogs`. lldb da terminale sul dispositivo (`device process attach`) è inaffidabile. Avvio: la linguetta si gonfia, "scoppia"
  in un globo di luce sulla pila e i dispositivi fanno un piccolo salto fuori prima di partire.
  ⚠️ La prima versione (pagina che entrava da destra ruotando come una
  porta) è stata bocciata: "si apre come una pagina qualsiasi di un sito" — non tornarci. Titolo
  della home "Libreria" con la sezione "Contenuti recenti". Nessun tasto per aprirla in fondo alla
  home (bocciato anche su Mac): si tira/clicca la pila, o ⌘L; "Apri la libreria" solo nello stato vuoto su Mac. Chiusura: tasto in alto (Esc), o trascinando dal bordo sinistro (solo
  alla radice). `ServerLibraryDrawerHost` avvolge la TabView in `RootTabView` (sta sopra anche alla
  tab bar); la pagina ha la sua `NavigationStack(path:)` e resta montata dopo la prima apertura.
  La pila si vede solo sulla radice della home (`handleVisible` da `onAppear`/`onDisappear`).
  Mac: `.ignoresSafeArea()` del cassetto solo su iOS (su Mac il contenuto finiva sotto la barra
  della finestra, titolo sparito); verificato sull'app vera il 2026-11-28 (barra pulita: ✨,
  profilo, ingranaggio, +). Su Mac la pagina della Libreria si monta all'apertura e si **smonta a portale chiuso**
  (`close()` con `completion`): montata e invisibile, i suoi tasti e la ricerca finivano nella barra
  della finestra sopra la home. E a Libreria montata la home nasconde i suoi tasti (`showsHomeToolbar`),
  così la barra della finestra non mescola le due schermate.
- **Riga episodio** (`SeriesEpisodeRow`): barra sempre visibile (vuota / a metà / piena viola
  `EpisodeProgressBar` con la tacca ✓, contorno della miniatura dello stesso viola se visto) e
  miniatura sempre vera: per gli episodi solo sul server `RemoteThumbnailView` (fotogramma dal file
  remoto, cache `thumbnails/remote-<sha>.jpg`, 2 alla volta).

## Elimina dal server e agganci facoltativi (dal 2026-12-21)

- **"Elimina dal server"** (voluto dall'utente: prima per togliere qualcosa dal Pi serviva SSH):
  tenendo premuto un film/serie in home e nella Libreria del server, un episodio nella scheda serie,
  e dal cestino in alto della scheda serie (stagione / serie intera). `Remote/ServerDeletion.swift`:
  ritrova il titolo nel catalogo per nome, `RemoteContentProvider.deleteFromServer` fa DELETE
  WebDAV dei file video, poi delle cartelle rimaste senza video (con le copertine dentro) e della
  copertina del titolo; il catalogo si rilegge (`.remoteCatalogChanged`). Toglie anche le voci in
  libreria (download compresi) e dal profilo. Lato nginx serve `dav_methods DELETE;` in
  `location /` del sito dei video (applicato sul Pi il 2026-12-21, backup
  `/home/nicop/curfs.nginx.bak-20261221-082305`); senza → `RemoteProviderError.deleteNotSupported`.
  DELETE di una cartella: URL con lo slash finale (nginx risponde 204, provato).
- **Agganci neutri** per la build personale, vuoti nella versione pubblica (l'app è quella di sempre):
  `SeriesExtras.provider` (`Views/SeriesExtras.swift`: episodi che mancano sia in libreria sia sul
  server, mostrati nelle loro stagioni della scheda serie, anche stagioni intere, con la pagina da
  aprire) e `DownloadsPanel.extension` (`DownloadsOverlay.swift`: altri download sotto quelli del
  dispositivo nello stesso popover in basso a destra, col numerino). Il tasto dei download è
  **uno solo e sempre visibile** (voluto dall'utente), montato in `RootTabView` sopra a tutte le
  schede e alla Libreria del server (su iPhone con le schede alzato di 58 pt per la barra); non
  rimetterlo dentro le singole schermate. Le stagioni "solo estensione" non contano per Riprendi/
  stagione iniziale: `entries` resta solo libreria + server.

## Profili (2.4.0, dal 2026-10-15)

Voluti dall'utente: un profilo (nome + foto facoltativa) che vive **sul server dei video**, non
sul dispositivo, con **libreria e minutaggio**, così iPhone, Mac e TV sono "lo stesso account"
(la prima versione sincronizzava solo il minutaggio: l'utente si aspettava anche la libreria). I
file scaricati restano del dispositivo: sugli altri lo stesso episodio compare in streaming.
**Obbligatori ovunque** (richiesta esplicita): senza profilo attivo `RootTabView` mostra solo
`ProfilesView(required: true)` ("Chi guarda?", con "Imposta il server…" se manca), non esiste
"Esci dal profilo"; la TV mostra solo "Chi guarda?" e senza profili sul server dice di crearne uno
dal telefono. Creazione/modifica/foto solo da iPhone/Mac; la TV sceglie e mostra le foto.
- Server: `.curfs/profiles/<id>/{profile.json,avatar.jpg,progress.json,library.json}` dentro la
  cartella dei video (nginx autoindex non elenca i nomi col punto ⇒ fuori dal catalogo, anche per
  la TV). Scrittura con WebDAV solo lì (`tv/server/nginx-curfs-profiles.conf`,
  `create_full_put_path`); sull'ingresso TV `:8092` solo PUT di `progress.json`/`library.json` di
  un profilo esistente (map + `if` → 403). Applicato sul Pi il 2026-10-15 (backup
  `/home/nicop/*.nginx.bak-20261015-*`).
- Chiave condivisa per nome (`SyncKey` in Swift = `normalized/episodeKey/movieKey` in
  `tv/app/js/profiles.js`, verificate identiche): `e:<serie>:<s>:<e>` / `m:<titolo>`, minuscole,
  senza accenti, solo lettere/cifre, senza "(anno)" finale — locale importato e streaming del Pi
  combaciano; nomi diversi ("Il Trono di Spade" vs "Game of Thrones") no.
- `library.json`: una voce per episodio/film, con `at` e `removed` (le rimozioni restano come
  voci per arrivare agli altri). `progress.json`: minutaggio. Per entrambi vince `at` (ms) più
  recente. `ProfileSync.performSync`: libreria (aggiunte → voci in streaming, rimozioni → via le
  voci **in streaming** aggiunte prima, mai i file scaricati), poi minutaggio (solo sugli item già
  in libreria), poi PUT di quello in cui il dispositivo è più avanti. Le aggiunte remote si
  applicano solo se più nuove dell'ultima sync (`Curfs.profile.libraryAppliedAt.<id>`) e non
  tolte qui nel frattempo (`Curfs.profile.pendingRemovals`, scritte da
  `LibraryMaintenance.delete`). ⚠️ "Elimina il download" di un episodio (`removeFromProfile:
  false`) libera spazio ma lo lascia nel profilo.
- Il percorso del file sul server serve per aggiungere in streaming: le voci lo portano se
  l'origine era in streaming; per gli scaricati/importati (che non ricordano da dove vengono, bug
  della prima versione: sul Mac non arrivava nulla dall'iPhone) lo trova `ServerPathResolver` nel
  catalogo di Cerca per nome (+ `ShowNameMatcher`). Una serie già in libreria tiene il suo nome
  locale per le voci nuove ("Game Of Thrones" vs "Game of Thrones").
- **File tolti dal server** (2026-11-08): a ogni sync (al massimo ogni 2 min)
  `removeMissingFromServer` elenca le cartelle dei file in streaming in libreria
  (`ProfileServer.missingFiles`); quelli spariti vanno via con `LibraryMaintenance.delete`, quindi
  anche dal profilo e dagli altri dispositivi. Nel dubbio (rete, errori ≠ 404) il file resta: un
  falso "sparito" lo toglierebbe ovunque. Gli scaricati restano. La TV nasconde già da sola i
  titoli che non sono più nel catalogo.
- Sync all'avvio, al ritorno in primo piano, quando cambia il numero di item (`ModelContext.didSave`
  + `fetchCount`: i salvataggi del minutaggio non la fanno partire), ogni 30 s di riproduzione e a
  pausa/chiusura (`persistProgress`).
- Primo profilo su iPhone/Mac: libreria e minutaggio locali si uniscono al profilo. Cambio
  profilo: prima si salva il vecchio (se fallisce non si cambia), poi via le voci in streaming e il
  minutaggio, arriva il nuovo; i download restano ed entrano nel nuovo. Sulla TV libreria e
  minutaggio di prima dei profili si buttano (deciso dall'utente). Sulla TV guardare un episodio
  aggiunge solo quello, "Aggiungi alla libreria" tutta la serie, "Rimuovi" toglie dal profilo.
- Cambio profilo (`ProfileSwitcher`): riga di foto, l'attivo primo e cerchiato; al tocco le due
  foto si scambiano di posto subito (chi entra fa un arco sopra, chi esce sotto: non si
  scontrano), il cambio vero va in background e se fallisce tornano com'erano. Voluto
  dall'utente al posto della lista con conferma.
- Collaudato il 2026-10-15 con autotest temporanei su una copia Mac con bundle ID diverso
  (⚠️ senza `container-migration.plist`: in `~/Library/Application Support` c'è un
  `default.store` di un'altra app che la migrazione si porterebbe via) e la logica TV con Node
  contro il Pi.

## Curfs AI (`Companion/`, dal 2026-11-09)

Voluta dall'utente: un "amico" che spiega cosa si sta guardando (personaggi, cosa ti sei perso,
una scena), **senza spoiler** salvo richiesta esplicita, chat breve che non si salva. iPhone e Mac
(sulla TV c'è una versione diversa, la riga in pausa: vedi Curfs TV). Gratis e legale:
- **Modello**: Apple Intelligence sul dispositivo (`FoundationModels`, contesto 8192 token). Dove non
  c'è (`deviceNotEligible`) i tasti non compaiono (`CompanionChat.isOffered`); se è solo spenta o in
  download la chat lo dice. Guardrail `.permissiveContentTransformations`: con quelli normali le
  risposte su Il Trono di Spade venivano bloccate ("unsafe content"). Il **tool calling col modello
  piccolo non funziona** (provato: non chiamava mai il tool) ⇒ tutto il contesto va nelle istruzioni,
  in inglese. La lingua della risposta va **ripetuta a ogni domanda** (`prompt(for:)`, lingua
  riconosciuta con `NLLanguageRecognizer`): la sola regola nelle istruzioni non bastava, con
  l'iPhone in inglese rispondeva in inglese a domande in italiano (2026-11-09, The Walking Dead).
  Il modello piccolo non sa chi parla nei sottotitoli e mescolava le trame-teaser di TVmaze con la
  scena ("Shane ha sparato a un tizio con le orecchie" invece di Andrea → Daryl): le istruzioni ora
  chiedono nomi espliciti, dicono che un nome a inizio battuta è chi viene chiamato, trattano le
  descrizioni come teaser e preferiscono "non è chiaro" a un'ipotesi. Limite residuo del modello.
  Dalla 2.6.0: i dialoghi vengono da **tutte** le tracce di sottotitoli unite (`DialogueReader.merge`):
  testo dalla traccia nella lingua di chi scrive, nomi di chi parla ("GLENN:") e rumori ("(GUNSHOT)")
  dalla traccia per non udenti; e per gli ultimi 2 episodi visti la trama vera dalla voce
  Wikipedia dell'episodio (`ContentInfoService.episodePlot`, sezione Plot, ultimi 1500 caratteri),
  citata nella riga delle fonti.
- **Contesto**: serie da **TVmaze** (`singlesearch` con `embed[]=cast&embed[]=episodes`, trova anche
  "Il Trono di Spade"), film da **Wikipedia** (sezione Plot/Cast; si cerca su wiki della lingua
  dell'app, poi it, poi en, e si segue il langlink inglese). Entrambi CC BY-SA, citati con link nella
  chat: non è il caso delle locandine (fair use), quindi è fuori da `EXTRA_POSTERS`. Più i dialoghi
  degli ultimi 5 minuti dai sottotitoli tx3g del file.
- **Anti-spoiler**: per le serie solo le trame degli episodi precedenti (ultimi 8) + la presentazione
  breve di quello corrente; per i film la trama tagliata in proporzione al minutaggio (−6%). Il tasto
  "Spoiler" (con conferma) ricrea la sessione e aggiunge il resto.
- ⚠️ **AVAssetReader rifiuta gli URL remoti** ("non-local URL", -11838): per lo streaming
  `RemoteSubtitleReader` legge il `moov` con richieste Range, ricava la tabella dei campioni della
  traccia tx3g e scarica solo quelle battute (~0,1 s dal Pi). Accetta solo risposte 206.
- UI: iPhone tasto ✨ nella barra del player (anche compatta), pannello in vetro a destra in
  orizzontale / in basso in verticale, il video va in pausa e riparte alla chiusura. Mac: colonna di
  360 pt accanto al video (⌘K), il video continua; il monitor dei tasti A/D di `MacVideoPlayerView`
  lascia passare le lettere se il first responder è un `NSText`. Dalla libreria: tasto Curfs AI →
  scegli serie/episodio/film del profilo; scheda serie: tasto in alto e menu di ogni episodio; film:
  menu contestuale. ⚠️ **Barra Mac (2.5.1)**: il tasto ✨ della Libreria/scheda serie sta in un
  gruppo a sé (`ToolbarSpacer(.fixed)` dopo di lui); messo attaccato ad avatar e + macOS 26 non si
  decideva su come raggrupparli e all'apertura ricostruiva la barra di continuo (icone che sparivano
  e si fondevano, avatar che ricaricava la foto). Visto catturando fotogrammi della finestra con
  `screencapture -l<id>` in sequenza; controprova senza ✨ = barra ferma. `isOffered` è una costante.
  Se nel player si va avanti di >20 s, al messaggio dopo si rileggono i dialoghi e
  la sessione riparte con le ultime battute della chat.
- Provato il 2026-11-09 con un collaudo da terminale (codice vero + stub) contro il Pi: GoT S1E2 e
  Doctor Strange 2, risposte giuste e rifiuto degli spoiler. Informativa aggiornata in app e sul sito.

## Curfs TV (`tv/`, dal 2026-10-14)

Web app per la TV Hisense VIDAA dell'utente, **non Swift**: HTML/CSS/JS senza framework né build
(`tv/app/`, moduli ES), servita dal Pi e aperta da un riquadro nel launcher della TV (installato
con le funzioni di Sidee, vedi `tv/README.md`). Scope voluto dall'utente: libreria, serie →
episodi, film → parte, rimozione, catalogo; **niente download** (una web app
non può salvare video sulla TV). Decisioni:
- **Sottotitoli** (2026-12-23, voluti dall'utente; prima esclusi): *Audio › Traccia / Sottotitoli*, sempre
  spenti quando si apre il player, se accesi restano accesi negli episodi dopo (stessa lingua). Chrome non
  espone le tracce `mov_text` degli mp4: le estrae `curfs-ai.py` (`GET /ai/subs?path=…[&track=N]`, cache
  `cues-*.json`, senza chiave Gemini) e le disegna `app/js/subtitles.js`. "Forzati" = dichiarati o con meno
  del 40% delle battute dell'altra traccia nella stessa lingua.
- Lingue come l'app (it/en/es/fr/de, fallback en) dalla lingua della TV (`navigator.language`),
  `app/js/i18n.js` con chiavi = testo italiano: un testo nuovo va aggiunto lì nelle 5 lingue.
- `catalog.js` è il port di `FileNameParser` + `HTTPTreeProvider.classify`/`resolveGroupsAndMovies`:
  se cambiano le regole di riconoscimento in Swift, allinearlo.
- Navigazione spaziale in `focus.js` (classe `f`), niente indici: prima la riga/colonna più
  vicina, poi l'elemento più in linea; destra/sinistra solo nella stessa riga. Zone `data-zone`
  (barra a sinistra `nav` / contenuto `main`): non si passa da una all'altra con la geometria ma
  con `toNav`/`toContent` in app.js (sinistra dal bordo → sezione aperta, destra → dove si era).
  Entrando in un gruppo con un `.f.active` (stagioni) si va su quello.
- **Barra a sinistra** (2026-11-08, voluta dall'utente al posto delle schede in alto): Libreria e
  **Server** (sulla TV la sezione Cerca si chiama così), grandi con icona e numero di titoli,
  profilo e firma M-Tre in fondo. Griglie a 6 colonne da 200 px.
- **Stagioni in colonna** (2026-11-08): prima erano schede a capo su più righe e "giù sopra una
  stagione non aperta la apre" ⇒ con 8 stagioni scendendo dalla 1 si finiva sulla 8 e la si
  apriva per forza (bug segnalato). Ora colonna stagioni + colonna episodi, ognuna scorre per
  conto suo (`data-pin` in `focus.js`: la pagina mostra il blocco intero), su/giù restano nella
  colonna (`onKey` della scheda, non la geometria), passare su una stagione mostra i suoi episodi
  dopo 140 ms (`arrive`) senza ridisegnare la pagina. Provata con Chrome headless pilotato via DevTools
  (tasti simulati) contro il Pi — ⚠️ non premere OK a caso: fa partire video e scrive il
  minutaggio del profilo (usare un profilo di prova).
- Lingua audio nel player (tasto Audio nella fila dei comandi): `video.audioTracks`, che in Chrome è dietro un flag
  (`AudioVideoTracks`): se manca lo dice. A ottobre 2026 tutti i video sul Pi hanno una sola
  traccia (ita). Lingua scelta ricordata (`curfs.audioLang`).
- TV lenta (MT9602): niente blur/ombre grandi, solo transform/opacity, scroll senza animazione.
- nginx: ingresso separato `:8092` solo LAN e **senza password** (il `<video>` della TV non gestisce
  la basic auth), `/media/` = cartella video, `/imdb/` = proxy per le locandine IMDb (niente CORS).
- **Player** (`app/js/player.js`, riscritto il 2026-11-21: "così è ingestibile"): ← → con salti
  che si sommano e accelerano tenendo premuto (10/30/60/120 s), applicati una volta quando ci si
  ferma; 0-9 = 0-90%; ↓/↑ fila di comandi (pausa, precedente, prossimo episodio, dall'inizio,
  episodi, audio, opzioni con velocità e sigla automatica); "Salta intro" e prossimo episodio ai
  titoli di coda da `/media/.curfs/intro.json` (vedi sigla sul server sopra). Barra con sigla/coda
  colorate, ora e "fine alle". Provato con Chrome headless + un proxy locale che inoltra `/media/`
  al Pi e **blocca i PUT** (così il minutaggio dei profili non si tocca).
- **Allineata a iPhone/Mac** (2026-11-28): la Libreria mostra i **Contenuti recenti** (titoli della
  libreria già guardati, dal più recente: `recentTitles()`; i mai aperti stanno su Server), barra
  degli episodi sempre visibile (vuota / a metà / piena viola con ✓). Riprendi era già "ultimo
  toccato, o il successivo se finito" (`continueTarget`/`resumeTarget`), e i titoli tolti dal server
  spariscono da soli (catalogo). Player: orologio e "fine alle" scattano insieme a ogni minuto
  (`startClock`/`tickMinute`, allineato al minuto): in pausa "fine alle" prima restava fermo.
  Sul Pi c'erano due correzioni mai tornate nella repo (zoom per le TV che danno 1280x720 in
  `index.html`, scroll con lo zoom in `focus.js`): riportate. ⚠️ `deploy.sh` usa `rsync --delete`
  e sul Pi c'è `diag.html` che non sta in `app/`: copiare i file a mano o aggiungerlo prima.
- **Curfs AI sulla TV** (2026-11-30, voluta dall'utente): in pausa, accanto al titolo, **una riga** (max ~65
  caratteri, mai a capo) con 1-2 emoji, un colore e uno stile scelti dal modello (`color`, `underline`,
  `highlight` = sfondo). **Gemini** chiamato dal server `tv/server/curfs-ai.py` (servizio `curfs-ai`,
  127.0.0.1:8097, nginx `/ai/` sull'ingresso :8092; chiave in `~/.config/curfs-ai/.env` sul Pi, **mai nella
  repo: è pubblica**). Le istruzioni non dipendono da una serie: gli esempi sono di altre opere (Lite li
  copiava parola per parola) e i protagonisti senza indizio sono "i primi del cast".
  - **Che frasi vuole l'utente**: MAI la cronaca della scena ("Verme Grigio urla la ritirata" = inutile), ma
    richiami a battute dette prima (sempre chi l'ha detta e perché conta ora: una citazione nuda "non vuol dire
    niente"), promesse/profezie, ironia, il dettaglio che si può non aver colto, il quadro più grande. Solo il
    passato: niente allusioni a quello che sta per succedere (con +10% di trama oltre la pausa uscì "Jaime e
    Brienne: chi l'avrebbe mai detto" prima che andassero a letto insieme, e "la lunga notte è finita" a 55:00).
    Personaggi di contorno con un indizio di 2 parole tra parentesi.
  - **Contesto** (`gather`, ~5-8 s sul Pi 4): TVmaze (cast, episodi); le trame Wikipedia di **tutti** gli
    episodi precedenti (ultimi 10 interi, gli altri 600 caratteri; cache 60 giorni); le **battute esatte** della
    sezione "Quotes" delle wiki Fandom degli episodi già visti (`episode_quotes`, wiki trovata da
    `fandom_wiki` provando nomi e verificando la pagina di un episodio; mai l'episodio in corso); la trama
    dell'episodio in corso tagliata a `pos/dur − 3%` (`plot_until`); sottotitoli del file se ci sono; **audio
    degli ultimi 100 s** e **3 fotogrammi** (−60/−20 s e la pausa). Film: trama/cast Wikipedia, stesso taglio.
  - **Scrittore** (`ask_gemini`, schema a passi): `scene` (chi parla, battute sentite) → `facts` (copiati dai
    testi) → 3 `candidates` di tipo diverso, ognuna con `based_on` (fatto + codice episodio). Sui titoli
    `scene = "CREDITS"` → nessuna frase.
  - **Redattore** (`review`, sempre Lite): riceve solo gli episodi citati in `based_on` + l'episodio fin qui;
    per ogni candidata vuole l'evidenza nei testi, « » solo per parole presenti, chi parla giusto, niente
    cronaca/futuro/pronomi ambigui; sceglie la migliore valida. >70 caratteri scartate prima. Se scarta tutto,
    secondo giro dello scrittore con le ragioni; poi niente frase (meglio niente che sbagliata). Log
    `journalctl -u curfs-ai`: `[i] OK/NO punteggio frase · problemi`.
  - **Modelli**: `GEMINI_MODELS` (ultimo = Lite, paracadute in parallelo); i Flash grandi scrivono se rispondono
    entro `CURFS_AI_PRIMARY_WAIT` s. ⚠️ Quota gratuita **20 richieste/giorno per ogni Flash grande**; Lite ha
    anche un limite al minuto (token: i test a raffica lo superano). 429 → panchina fino al `retryDelay`
    (breve: aspetta e riprova), timeout → panchina 10 min (`_bench`). `gemini-2.5-flash` dà 404 alle chiavi
    nuove. `thinkingLevel` da `CURFS_AI_THINKING` (low). Uso: ~10-15 s dalla pausa alla frase.
    `python3 curfs-ai.py --context '<json>'` mostra il contesto senza chiamare Gemini.
  - **TV** (`app/js/ai.js`): parte 450 ms dopo la pausa, scintilla che pulsa + "Curfs AI sta guardando la
    scena" + tre puntini, poi le parole entrano una alla volta. **Una frase vale 10 minuti di video** da dove
    è nata (pause dentro quel tratto la rimostrano); ultima frase e le 6 precedenti in localStorage
    `curfs.ai.<id>`, mandate al server per non ripetersi. Spento su sigla e titoli di coda (`intro.json`; coda
    quasi mai riconosciuta → ultimi 120 s). Emoji come immagini Twemoji (jsDelivr). Senza chiave
    (`/ai/health` → `key: false`) il chip non compare.
- **Sincronizzazione della TV** (2026-12-26): il minutaggio si salva solo se la posizione è cambiata (`save` in player.js,
  `persistProgress` su iPhone/Mac): in pausa si riscriveva la stessa posizione con l'ora di adesso e si cancellava quello
  guardato altrove. `keepFresh` in app.js rilegge profilo (45 s) e catalogo (5 min) senza riavviare; `play` fa un `pull` prima
  di aprire il player. Errori di rete su una sottocartella o su un `profile.json` non valgono come "sparito".
- **Siri → TV** (2027-01-01, "avvia <titolo> [con <profilo>] su Curfs", anche da HomePod): `Curfs/Siri/TVPlayback.swift`
  (App Intent + frasi, `AppShortcuts.xcstrings`) scrive `.curfs/play.json` `{id, title, profile?}`; il servizio
  `tv/server/curfs-siri.py` accende la TV e apre Curfs; `tv/app/js/remote.js` legge la richiesta (subito e ogni 2 s, età
  dagli header del server, una volta sola) e `playRequested` in app.js cambia profilo e riprende. Le frasi accettano un
  solo parametro: titolo e profilo sono un'unica entità, quindi il profilo va PRIMA di "su Curfs". I titoli sono quelli del
  server, riletti quando l'app torna attiva (`TVTitleStore.refresh`): uno nuovo Siri lo conosce dopo aver aperto l'app.
  - **Senza iPhone** (2027-01-01, voluto dall'utente): `tv/server/curfs-casa.py` è un ponte HomeKit sul server (HAP-python,
    porta 51888 solo LAN): "Ehi Siri, accendi True Detective con Bru" dall'HomePod. Scrive lo stesso `play.json`.
    **Un accessorio solo ("Curfs") con un interruttore per titolo e per titolo + profilo**, non uno per titolo: Casa faceva
    confermare 24 accessori e i nuovi finivano in un'altra stanza; così sta tutto nella stanza dell'accessorio. Numeri
    stabili in `casa-ids.json` (iid = numero × 10; oltre 90 numeri si apre un secondo accessorio), cartella riletta ogni
    30 s, al primo collegamento si presenta vuoto, più interruttori insieme ("accendi tutto") si ignorano. Le stanze non
    si possono assegnare da fuori: l'entitlement HomeKit non c'è con l'account gratuito.
  - VIDAA: MQTT su 36669 (libreria vidaa-control, abbinamento una volta col codice: `curfs-siri.py --pair`, token in
    `token.json` rinnovato ogni giorno). Da spenta è in `fake_sleep_0`: il Wake-on-LAN non la sveglia, KEY_POWER sì
    (interruttore: solo se dice di dormire). Curfs è `appId: curfstv` nell'`applist`. Da spenta al video ~10 s;
    la partenza senza tasto premuto funziona.
- `tv/server/faststart.sh`: sposta il `moov` all'inizio (ffmpeg `-c copy`); senza, sulla TV ~7 s
  per partire. Sul Pi gira anche di notte da cron.

## Decisioni/gotcha non ovvi dal codice

- **Griglie di card responsive**: `LibraryHomeView` / `SearchView` NON usano
  `GridItem(.adaptive(...))` — a larghezze piccole (12 mini / SE, Display Zoom, Dynamic Type
  grande) l'adaptive sceglieva una colonna troppo larga e le card sforavano lo schermo. La
  larghezza va letta da un `GeometryReader` esterno che avvolge l'intera `ScrollView` (non da
  `.onGeometryChange` sulla griglia stessa — quella strada, usata in un primo tentativo, ha un suo
  problema separato, vedi sotto), passata a `CardGrid.columns(forWidth:)`, che restituisce un
  numero intero di colonne `.flexible` (minimo 2): queste NON possono eccedere lo spazio
  disponibile, è garantito dal layout system.
- ✅ **Risolto (2026-09-14) il bug del "margine sinistro perso"** che per mesi era sembrato un
  bug del layout system (`ScrollView`+`VStack`, vedi storia sotto): la causa vera era
  **`AppBackground`**, non le view che sembravano sbagliate. Il cerchio sfocato più grande dello
  sfondo (`Circle().frame(width: 440, height: 440)`) "trapelava" come ideal-size dell'intero
  `ZStack` di sfondo verso l'alto — confermato misurando la geometria a runtime (non solo per
  teoria): su schermi più stretti di 440pt (qualunque iPhone: il più largo, i Pro Max, arriva a
  428/430) lo `ZStack` che contiene `AppBackground()` (in `LibraryHomeView`/`SearchView`/
  `SeriesDetailView`, tutte le view che lo montano) finiva centrato su una
  larghezza fittizia di 440pt invece che sulla larghezza vera dello schermo, spingendo fuori dal
  bordo sinistro tutto il contenuto per metà della differenza — inosservabile sugli schermi più
  larghi (13 Pro Max: solo 6pt di offset, sotto la soglia percepibile), vistoso su quelli più
  stretti (12 mini/11 Pro, 375pt: 32pt di offset, testo tagliato). Spiega perché sembrava
  "isolato in `ContinueWatchingCard`/testi di sezione" (erano solo i figli più a sinistra della
  gerarchia a mostrarlo per primi) e perché nessun tentativo sulla griglia/`VStack`/padding
  aveva funzionato: il problema non era mai stato lì. Fix: `.frame(maxWidth: .infinity)` da solo
  NON basta (con una proposta di size "nil" si limita a inoltrare la richiesta al figlio invece
  di forzare un riempimento) — serve avvolgere il contenuto di `AppBackground` in un
  `GeometryReader`, che riporta sempre e solo la size che gli viene proposta, mai quella dei
  figli, tagliando il leak alla radice. Diagnosticato misurando `g.frame(in: .global)` via sonde
  `GeometryReader` temporanee loggate con `os.Logger` (non `print()`: su simulatore non passa
  per `log stream`/os_log, si perde) e confrontando due simulatori (uno stretto, uno largo)
  creati ad hoc con `xcrun simctl create`/`log stream --predicate 'subsystem == "..."'` — utile
  da ricordare come tecnica se si ripresenta un bug di layout simile "isolato ma non capito".
- Le card di griglia (`ShowCardView`, `MovieCardView`, `SearchResultCard`) usano
  `.aspectRatio(_, contentMode: .fit)` + `.frame(maxWidth: .infinity)` per non spingersi oltre la
  colonna; dove la miniatura ha già un frame fisso (`EpisodeRowView`, header di `SeriesDetailView`)
  resta `.fill` (è comunque limitata).

- **`LibraryStorage.thumbnailsDirectory` è in Application Support, NON in Caches**: un
  aggiornamento di iOS (26.1.2) ha svuotato `Caches/` sul dispositivo reale e le miniature degli
  episodi scaricati sono sparite (card grigie) — comportamento di sistema documentato, non un bug
  del codice: iOS può ripulire Caches quando vuole. I video restano al sicuro in
  `mediaDirectory` (Documents), le miniature no se stanno in Caches. `ThumbnailImageView` inoltre
  si rigenera da sola al volo se il file manca (chiama `ThumbnailGenerator.generateIfNeeded`),
  quindi qualunque perdita futura si ripara da sé aprendo la libreria, senza bisogno di un tasto
  manuale. `fingerprintsDirectory` (impronte/risultati sigla-coda) resta invece in Caches
  DI PROPOSITO: quel sistema è già progettato per ricalcolarsi da solo in background con
  indicatore di stato visibile (vedi sezione sigla/coda) se la cache manca, quindi lì Caches va
  bene com'è.

- **Liquid Glass non anima la propria rimozione** se una view viene tolta dall'albero con
  `if condition { view }.transition(...)` — sparisce di scatto. Soluzione: tenere la view sempre
  montata e animare proprietà semplici (`.opacity`, `.scaleEffect`, `.blur(radius:)`), che
  funzionano in entrambe le direzioni sotto la stessa `withAnimation`. Vedi `PlayerView.body`
  per `PlayerControlsOverlay` **e** per `NextEpisodePromptView` (stessa regola applicata dopo:
  prima era `if vm.showNextEpisodePrompt { NextEpisodePromptView(...) }.transition(...)`,
  spariva di scatto invece di sfumare all'"Annulla"; ora è sempre montata, `next` è opzionale, e
  il countdown/reset è guidato da `isPresented` via `.onChange` invece che da `.onAppear`/
  `.onDisappear` — che con la view sempre montata scatterebbero una volta sola in assoluto).
- **Streaming poi scaricato**: restano due `MediaItem`, ma `RemoteDownloadManager.inheritStreamingProgress`
  copia posizione/visto/ultima visione sulla copia scaricata (la voce streaming non si cancella:
  potrebbe essere aperta nel player). A pari data "Continua a guardare" e `findNext` preferiscono il
  file scaricato.
- **Pannello "Prossimo episodio"**: compare all'inizio dei titoli di coda riconosciuti, altrimenti
  negli ultimi 20 s. "Annulla" vale finché non si esce da quella zona (`nextPromptDismissed`); il
  countdown avanza solo mentre il video va (`.task(id: isPresented && isPlaying)`). `isPlaying` segue
  `timeControlStatus` via KVO: le pause decise dal sistema (background, chiamate, cuffie) aggiornano
  l'interfaccia.
- **Picture-in-Picture (iPhone)**: `Player/PictureInPictureSession.swift`, singleton che possiede
  l'**unico** `PlayerLayerContainerView` dell'app (`VideoPlayerLayerView` lo riusa sempre) e il
  controller PiP legato a quel layer. Tasto PiP → parte la finestrella e il player a schermo intero
  si chiude (`dismissToken`), `PlayerView.onDisappear` NON chiama `vm.stop()` se `pip.detach(vm)`;
  "ripristina" riapre il player da `RootTabView` (`restoring` → `PlayerView(resuming:)`, stesso
  `PlayerViewModel`, `start()` idempotente) e il completion di sistema si chiama in `attach`. Uscendo
  dall'app mentre va parte da solo (`canStartPictureInPictureAutomaticallyFromInline`), rientrando
  si richiude (`stopIfPlayerIsOpen`). Chiuso con la X a player chiuso → `vm.stop()` (progressi salvati).
  Serve `UIBackgroundModes = audio`: Xcode non lo accetta come `INFOPLIST_KEY_`, sta in
  `Curfs-iOS-Info.plist` alla radice (fuori dal gruppo sincronizzato, sennò finirebbe anche nel
  target Mac), `INFOPLIST_FILE` solo nei due blocchi del target iOS, unito al plist generato.
- **Barra in alto del player iPhone** (`PlayerControlsOverlay.topBar`): `ViewThatFits` tra la
  versione completa (tutti i tasti: PiP, episodio successivo, rotazione, `TracksMenu`, velocità) col
  titolo `fixedSize` — quindi scelta solo se il titolo ci sta per intero — e quella compatta
  (rotazione + "⋯" `PlayerOptionsMenu` con tutto il resto, sottomenu `Picker` `.menu`). Voluto
  dall'utente: il menu solo quando il titolo verrebbe tagliato. Menu velocità/tracce/"⋯" sono view a
  sé che non leggono `currentTime`: ridisegnandosi 4 volte al secondo il menu aperto perdeva il tocco.
- **Lingua audio ricordata** (2.4.6-2.4.7): l'ultima scelta (`Curfs.audioLanguage`, "lang:<tag>"
  o "name:<nome>" per le tracce `und`) si riapplica a ogni video che ce l'ha.
  `appliesMediaSelectionCriteriaAutomatically = false` sul player: con la scelta automatica iOS
  segue la lingua del telefono (l'iPhone dell'utente è in inglese) e rimetteva l'inglese. Su
  iPhone la preferenza si salva **solo** da `selectAudioTrack` (scelta dal menu); su Mac anche da
  `mediaSelectionDidChangeNotification` (menu di AVPlayerView), solo `#if os(macOS)`: nella 2.4.6
  l'osservatore c'era anche su iOS e salvava come preferenza l'inglese scelto dal sistema.
- **Player che scattava mentre il video va** (2.4.7-2.4.8, visto scorrendo il menu tracce con
  tante tracce: tornava in cima, voci sovrapposte in dissolvenza, lag solo in riproduzione).
  Cause, tutte da non reintrodurre:
  - `handleTick` (4 volte al secondo) scriveva `item.playbackPosition`/`lastPlayedAt` sul
    `MediaItem` di SwiftData ⇒ si ridisegnavano le schermate della libreria rimaste sotto il
    player. Ora il modello si aggiorna solo in `persistProgress` (ogni 5 s, pausa, chiusura); a
    fine episodio `didFinish` va messo prima di `persistProgress` (sennò la posizione 0 diventa la fine).
  - `isInIntro`/`isInCredits` riassegnati a ogni tick: con `@Observable` anche un valore uguale
    fa ridisegnare chi li legge ⇒ si assegnano solo se cambiano.
  - Il body di `PlayerControlsOverlay` leggeva `currentTime`: ora la barra del tempo è
    `PlayerTimeBar`, view a sé. **Nessuna parte del body dell'overlay deve leggere `currentTime`.**
  - `TracksMenu` è `Equatable` su `TrackState` (copia dei valori) e non legge il view model.
- **Menu tracce**: nativo (`Menu`, l'utente ha bocciato un popover fatto a mano: "non è nativo").
  In cima a ogni lista una `Label` (non un `Button` disattivato: la closure cambia sempre e fa
  ricostruire il menu) con icona e nome: i titoli di sezione dei menu (Section, label del Picker
  in linea) sull'iPhone non comparivano affatto.
- **Audio/sottotitoli** (`PlayerViewModel.loadMediaSelections`): solo tracce dentro al file
  (`AVMediaSelectionGroup` audible/legible, i sottotitoli "solo forzati" esclusi dalla scelta); le
  voci compaiono solo se c'è qualcosa da scegliere. Su Mac lo dà AVPlayerView. Nel tasto a sé
  (`TracksMenu`) sono liste piatte con intestazione, non sottomenu: nei sottomenu iOS non si può
  trascinare il dito e rilasciare sulla voce (segnalato come "tocco rotto").
  **Nomi delle tracce** (`Player/SubtitleLabeler.swift`): gli mp4 dell'utente (convertiti da mkv)
  hanno 4-5 tracce tx3g tutte `und` → "Lingua sconosciuta" ×5, inutilizzabili. La lingua si
  riconosce dai primi 40 sottotitoli (`AVAssetReader` sulla sola traccia + `NLLanguageRecognizer`,
  soglia 0.8; lituano/lettone non supportati da NL → dalle lettere tipiche, solo se frequenti:
  "Māui" faceva lettone un film inglese), "(non udenti)" da rumori tra parentesi/"Nome:"/tutto
  maiuscolo, "(parti straniere)" se la traccia pesa < 1/7 della più grande, tracce < 200 byte
  nascoste (ce n'è una vuota da 11 byte). Mappa opzione↔traccia per ordine, solo se il numero
  coincide; altrimenti "Sottotitoli N". Verificato su GoT S1 e Oceania.
- **Doppio tap per skip ±10s** (`PlayerGestureZones`, zone sinistra/destra + zona centrale per
  mostra/nascondi controlli): il timestamp dell'ultimo tap va aggiornato a `now` dopo ogni salto
  registrato, MAI azzerato a `nil` — azzerarlo (bug reale, corretto) faceva sì che un terzo tap
  ravvicinato fosse trattato come "primo tap di una sequenza nuova" (mostra/nasconde i controlli)
  invece di continuare la sequenza di salti: con tap rapidi ripetuti si alternava
  salto/mostra-nascondi invece di accumulare i salti come da doc in cima al file.
- **Rotazione persistente**: senza un `AppDelegate` con `supportedInterfaceOrientationsFor:`,
  un'app SwiftUI-lifecycle pura perde l'orientamento richiesto esplicitamente ogni volta che la
  scena torna attiva dal background (ricade sul default di Info.plist = verticale). Fix:
  `OrientationController.currentMask` come unica fonte di verità, letta da `AppDelegate`; più un
  riallineamento di sicurezza in `PlayerView.onChange(of: scenePhase)`. Il passaggio all'episodio
  successivo (`playNext`) non deve resettare l'orientamento: `PlayerViewModel.stop(resetOrientation:)`.
- **Riconoscimento intro/titoli di coda** (riscritto il 2026-11-09, 2.6.0): NON basato su
  timing/percentuali (esplicitamente rifiutato dall'utente come inaffidabile). **Audio + video**:
  - ⚠️ Perché non solo fotogrammi (la versione fino alla 2.5.1): un fotogramma ogni 1,5 s per
    episodio, ma due episodi non vengono mai campionati negli stessi istanti della sigla, e in una
    sigla montata veloce mezzo secondo è già un'altra inquadratura ⇒ su The Walking Dead S2
    combaciavano 6-14 fotogrammi su ~40, sigla di 15 s o niente, coda mai. Non reintrodurlo.
  - `AudioFingerprint`: impronta audio stile Haitsma-Kalker (8 kHz mono, FFT 2048, 33 bande
    300-2000 Hz, 32 bit ogni 0,1 s) di finestra iniziale (≤ 10 min / 40%) e finale (≤ 5 min / 35%),
    per **ogni traccia audio** (fino a 3, una passata): in TWD S2E06 il doppiaggio italiano viene da
    un'altra fonte e la sigla combacia solo con la traccia inglese. `longestCommon` prova **tutti**
    gli sfalsamenti (conta i codici con ≤ 10 bit diversi; il picco deve staccarsi 1,6× dal fondo),
    poi i tratti con errore medio su 2 s < 0,38 (a caso 0,5; AC3 0,1-0,25, AAC compresso di GoT
    ~0,31: con soglia 0,3 si spezzava), con ±0,1 s di tolleranza e **più pezzi a sfalsamenti
    vicini** (GoT S1E1: sigla rimontata, metà a uno sfalsamento e metà a 1 s di distanza).
    Gli hash identici al bit sono troppo rari per votare lo sfalsamento: non usarli.
  - `VideoMatchVerifier`: allo sfalsamento dell'audio confronta i fotogrammi (dHash, ogni 0,5 s,
    stessi istanti nei due file). Scarta il tratto se i fotogrammi uguali sono < 4 o < 25% (musica
    che torna in scene diverse); 25% e non 50% perché la mappa della sigla di GoT cambia tra
    episodi. Inizio = primo fotogramma uguale se entro 10 s dall'inizio della musica; fine = ultimo
    uguale + i neri dopo, mai prima della fine della musica. I titoli di coda: solo audio (i nomi
    scorrono diversi).
  - Consenso tra vicini (`consensus`): mediana dei bordi, **anche della fine** (il confronto più
    lungo a volte supera la sigla: scene buie dopo la sigla che si somigliano per caso).
  - Collaudato con un harness da terminale sugli stessi file dell'app contro la verità a occhio
    (fotogrammi prima/dopo i bordi): TWD S2E3-6 e GoT S1E1-4, sigla giusta in tutti e 8 (pilot GoT
    7:17 contro 7:16 reale, bordi entro ~1 s). ~9 s di audio per episodio su Mac (3 tracce AC3).
  - Sul dispositivo solo file locali (`siblingEpisodes` vuoto, `fingerprint` nil per `isRemote`).
  - **Sigla calcolata dal server** (2026-11-21, idea dell'utente: "il server lo fa di notte con
    calma, il locale non viene sovrastato e rimanda al server, un po' come p2p"):
    `tv/server/curfs-intro.py` è il port in Python/ffmpeg/numpy dello stesso algoritmo (stesse
    soglie: se cambiano qui, allinearlo e alzare `VERSION`). Gira sul Pi a mezzanotte (dopo un faststart, così
    analizza i file definitivi) su tutta la cartella video e scrive `SC/.curfs/intro.json` (chiave = percorso relativo). Lo leggono la TV
    e `ServerIntroIndex` (`Remote/`): in streaming è l'unica fonte; per i file locali vale solo
    finché l'analisi locale non risponde o se questa non ha trovato niente (`localIntroResolved`
    in `PlayerViewModel`). Ogni analisi locale nuova (`IntroCreditsAnalyzer.analyze`) va al server
    in `.curfs/intro-devices/<sha256>.json` solo se il file del server ha la stessa dimensione
    (HEAD; un import da altra fonte ha tempi diversi); il Pi la prende ogni 10 min (`--merge-only`)
    al posto della sua analisi. **Orario e "Analizza ora" dall'app** (2026-11-22, voluti
    dall'utente): un solo cron ogni minuto `curfs-intro.py --tick` (vedi `tv/README.md`) legge
    `.curfs/intro-settings.json` (orario/on-off, da *Fonte remota › Sigla sul server*,
    `RemoteSourceSettingsView`) e `.curfs/intro-requests/` (scritti dall'app col WebDAV già aperto
    su `.curfs/`, niente servizi nuovi), e scrive `.curfs/intro-status.json`. In `SeriesDetailView`
    il riquadro della sigla ha due righe: il dispositivo e il server (stato per episodio da
    `ServerIntroIndex.states`, "Analizza ora" per i mancanti, ⟲ per rifare la stagione con `force`;
    ricontrolla ogni 15 s finché qualcosa è in coda). Percorsi sul server degli episodi = id del
    catalogo (`e|<percorso>`) o URL della voce in streaming. I titoli di coda di GoT non combaciano mai (musica finale diversa
    per episodio): lì niente coda, è normale.
  - Due cache su disco: `FingerprintStorage` (impronte per episodio, `cacheVersion` bump-abile) e
    `IntroCreditsStorage` (il *risultato* dell'analisi per episodio, legato a `analysisVersion` +
    durata + firma dei vicini usati). La seconda rende il "salta intro" deterministico e immediato
    dalla seconda visione, invece di riconfrontarsi ogni volta coi vicini del momento.
  - **Pre-calcolo prima del play = coda unica `IntroAnalysisQueue`** (MainActor, un worker in
    background, un episodio alla volta, legge la libreria da `AppModelContainer.shared.mainContext`).
    Tutti gli altri punti si limitano ad accodare: avvio app (`IntroCreditsWarmup` →
    `enqueueLibrary`), import da File e download finalizzati (`enqueueShows`: TUTTA la serie,
    i nuovi prima — un episodio nuovo cambia i vicini e quindi la cache degli altri), apertura di
    una stagione in `SeriesDetailView` e episodio successivo nel player (`prioritize`: solo un cambio
    di ordine, passano in testa). ⚠️ **Mai far girare l'analisi dentro un `.task` di una view**:
    bug reale (2026-09-30) — l'analisi girava nel `.task` di `SeriesDetailView`, uscire/cambiare
    stagione lo cancellava a metà di un episodio e `FingerprintExtractor`/`analyze` salvavano
    comunque impronte parziali + risultato vuoto ⇒ quell'episodio restava in cache "analizzato,
    nessuna sigla", uno bruciato a ogni uscita. Ora entrambi **non salvano nulla se
    `Task.isCancelled`**, e i chiamanti in quel caso usano `IntroAnalysisStatus.abandon` invece di
    `finish`. Il player usa un'istanza propria dell'analizzatore, la coda usa `.shared`.
    `isInIntro` ha 5 s di anticipo sul bordo. Lista vicini condivisa via
    `PlayerViewModel.siblingEpisodes(of:in:)`.
  - **Dipende dalla durata reale dell'episodio**: `analyze` esce (senza cache) se `duration < 90`
    — tipico subito dopo l'import, prima che `MediaDurationMeasurer`/`PlayerViewModel.resolveDuration`
    la misurino. `PlayerViewModel.onDurationResolved()` rilancia l'analisi una volta appena la
    durata è nota, così il pulsante compare anche alla PRIMA riproduzione di un episodio appena
    importato invece che solo dalla seconda.
  - **Indicatore di stato** (`IntroAnalysisStatus`, `@Observable`): in `SeriesDetailView` mostra
    un progresso "Analisi sigla… N/M" mentre l'app calcola. Aggiornato da tutti i punti di warm;
    solo informativo, non tocca la logica. `IntroCreditsAnalyzer.cacheStatus(for:siblings:)` è la
    lettura di sola cache usata per popolarlo senza ricalcolare (`.missing` / `.readyNoIntro` /
    `.readyWithIntro`). **"Pronto" (cache valida) ≠ "sigla trovata"**: un episodio può essere
    analizzato con successo (niente da ricalcolare) SENZA che sia stato trovato un tratto in
    comune coi vicini — es. un solo vicino disponibile e nessun consenso, o davvero nessuna sigla
    condivisa. `IntroAnalysisStatus` tiene `ready` e `readyWithIntro` distinti apposta; l'indicatore
    mostra "Salta intro pronto" ✓ solo se `withIntro` conta gli episodi con sigla davvero trovata,
    "Nessuna sigla riconosciuta per questa stagione" se `ready == total` ma `withIntro == 0`. Prima
    di questa distinzione "pronto" ✓ compariva anche per stagioni senza alcuna sigla rilevata —
    sembrava un bug ("dice pronto ma non c'è il pulsante") quando in realtà l'analisi aveva
    semplicemente concluso "niente da saltare qui".
  - **Mai in streaming**: `siblingEpisodes` è popolato solo per item locali (confronterebbe
    fotogrammi di ogni episodio via rete).
  - **Tasto manuale "Ricalcola"** (icona ⟲ accanto all'indicatore in `SeriesDetailView`): agisce
    **solo sugli episodi della stagione mostrata** (`IntroAnalysisQueue.recompute(ids)`): ferma
    il worker e aspetta che si fermi (così non riscrive i file appena cancellati), cancella i file
    di quegli episodi (`IntroCreditsAnalyzer.resetDiskCache(for:)`, per prefisso UUID),
    `IntroAnalysisStatus.reset(ids)`, poi li rimette in testa alla coda. Le altre stagioni/serie
    non vengono toccate.
- **Scheda serie unica `SeriesDetailView`** (2026-10-13, su richiesta dell'utente: prima c'erano
  due schede diverse — in Cerca uno sheet streaming/aggiungi senza progressi né download per
  episodio, in Libreria una pagina con progressi ma senza download). Ora la stessa pagina (push,
  non sheet) si apre da Cerca e da Libreria e **unisce** gli episodi in libreria (locali + voci
  streaming della serie `showName`) con quelli del catalogo del server, chiave stagione|episodio:
  il locale vince sullo streaming. Da Libreria il titolo remoto si cerca nel catalogo per nome
  (`ShowNameMatcher`, best-effort); da Cerca `showName` è la serie in libreria che corrisponde
  (stesso matcher) o il nome del server, cambiabile con "Salva in:". Tap su un episodio = file
  scaricato se c'è, altrimenti streaming; la "libreria" passata al player contiene tutti gli
  episodi di tutte le stagioni (scaricati e non) per l'auto-avanzamento. Ogni riga ha il proprio
  tasto download con anello di progresso (tocca per annullare) — per questo `RemoteDownloadItem`
  espone ora la `request` (serie/stagione/episodio/titolo) e `RemoteDownloadManager` ha
  `download(show:season:episode:)`/`movieDownload(title:)`. Il catalogo è condiviso tramite
  `RemoteContentProviderRegistry.shared` (si ricrea da solo al cambio di configurazione;
  `invalidate()` per il pull-to-refresh di Cerca) invece di un provider per view.
- **Film**: tap = riproduci subito (in Cerca: il file scaricato se c'è, poi la voce streaming già
  in libreria, sennò una nuova — `RemoteTitleActions.playableMovie`), **tenendo premuto** si
  scarica / si aggiunge ai Film / si cambia copertina. Niente più scheda film a tre pulsanti
  (bocciata dall'utente). In Libreria un film ancora in streaming ha "Scarica per l'offline" nel
  menu contestuale (`RemoteTitleActions.download(_:)`: stesso URL dello streaming).
- **"Continua a guardare"** in home mostra un solo item (l'ultimo in assoluto per
  `lastPlayedAt`), non tutti i video a metà. Dentro una serie, "Riprendi"
  (`ShowSummary.nextToWatch`) punta all'ultimo episodio *di quella serie* effettivamente lasciato
  a metà (per `lastPlayedAt`), non al primo non finito in ordine numerico.
- **Eliminazione libreria**: esistono già eliminazione per singolo episodio/film (context menu),
  intera serie (context menu in home) e singola stagione (tasto cestino in `SeriesDetailView`,
  tramite `LibraryMaintenance.deleteSeason`). I file vengono copiati nel sandbox dell'app
  all'import: cancellare la sorgente originale non li tocca, vanno eliminati dall'app stessa.
- **Sezione "Cerca" / streaming remoto** (`Remote/`, `Views/Search/`): si collega a un server
  HTTP statico dell'utente (Raspberry Pi via Tailscale) che espone una cartella di video con
  elenchi di directory in JSON (nginx `autoindex_format json`). Decisioni non ovvie:
  - **Nessun endpoint speciale lato server**: `HTTPTreeProvider` cammina l'albero delle
    directory e riusa `FileNameParser` (le stesse euristiche dell'import da Files) per
    ricostruire film/serie/stagioni/episodi. Il contratto lato server è solo: elenchi JSON +
    supporto alle richieste Range sui file. Catalogo calcolato una volta e tenuto in memoria
    per la vita del provider (ricreato solo al cambio di `RemoteSourceConfig`).
  - **Config in `RemoteSourceStore`** (UserDefaults, non Keychain: app personale monodispositivo).
    Salvandola si emette `.remoteSourceConfigChanged`, che fa ricostruire il provider in `SearchView`.
    Il provider si costruisce sempre da `RemoteContentProviderRegistry.makeProvider(config:)`.
  - **Streaming vs download**: `AVPlayer` legge l'URL remoto direttamente (richieste Range), con
    gli header di auth passati via `AVURLAssetHTTPHeaderFieldsKey` (vedi `PlayerViewModel.makePlayer`).
    Il download offline (`RemoteDownloadManager`) resta come opzione secondaria e usa lo stesso URL.
  - **Download offline = URLSession di background** (`BackgroundDownloadEngine` dentro
    `RemoteDownloadManager.swift`): singleton, sessione legata a `com.nicoloperri.Mediapple.downloads`,
    `sessionSendsLaunchEvents = true`. Prosegue con l'app sospesa e in caso di interruzione
    (app chiusa, rete caduta) riprende da `resumeData` invece che da zero, con ritenta
    automatica (backoff 1/2/4/8 s) e pulsante "riprendi" manuale nel `DownloadsOverlay`
    (nuovo stato `.paused`). Il registro dei download vive in
    `Application Support/Downloads/records.json` (+ `<id>.resume`, `staging/<id>`) così
    sopravvive alla chiusura. `AppDelegate.application(_:handleEventsForBackgroundURLSession:)`
    gira il completion handler di sistema a `RemoteDownloadManager.shared`. La finalizzazione
    (staging → libreria + `MediaItem`) può avvenire dopo un rilancio headless: per questo il
    `MediaItem` si crea su `ModelContext(AppModelContainer.shared)` — **container SwiftData
    unico condiviso** con la scena (`CurfsApp` usa `.modelContainer(AppModelContainer.shared)`),
    non più `.modelContainer(for:)`. `RemoteDownloadManager()` non è più istanziabile:
    usare `.shared`.
    Le righe "Completato" vengono tolte dal registro da sole appena non resta nessun download
    attivo (`BackgroundDownloadEngine.pruneCompletedIfIdle`, anche all'avvio): prima il pannello
    si nascondeva ma quelle non chiuse con la X ricomparivano tutte al download successivo. La X
    su una riga completata toglie solo la riga (l'episodio resta in libreria); su un download in
    corso lo annulla. Le fallite restano finché non si riprovano/chiudono.
  - **`MediaItem.remoteURLString`**: se valorizzato l'item è in streaming (nessun file locale,
    `relativePath` vuoto, `playbackURL` punta al remoto). Attributo opzionale ⇒ migrazione
    SwiftData automatica. Gli item remoti **compaiono nelle griglie** Serie TV / Film come
    quelli locali (badge `StreamingBadge`): se lo stesso episodio/film esiste sia locale sia
    streaming, `ShowSummary.groups` / `LibraryHomeView.movies` tengono il locale e nascondono
    il doppione remoto. `LibraryMaintenance.delete` e `ThumbnailGenerator` saltano il
    filesystem per questi item.
  - **Persistenza lazy**: guardando in streaming senza "aggiungere", l'item viene inserito in
    SwiftData al primo avanzamento reale (`PlayerViewModel.persistProgress`, item ancora senza
    `modelContext`) e da lì compare in "Continua a guardare" e in griglia.
  - **Aggiungi alla libreria (streaming)** (`SeriesDetailView.addAllToLibrary` /
    `RemoteTitleActions.addMovieToLibrary`): inserisce voci `MediaItem` remote per l'intera stagione / il film
    **senza scaricare**. È l'azione primaria; il download offline via `RemoteDownloadManager`
    (`downloadSeason` / `downloadMovie`) è l'alternativa secondaria.
  - **Serie di destinazione** (menu "Salva in:"): `effectiveShowName` = target scelto tra le
    serie locali già presenti, oppure il nome remoto per una serie nuova. Serve perché il nome
    remoto "prettificato" (`il-trono-di-spade` → `Il Trono Di Spade`, vedi
    `HTTPTreeProvider.prettify`) spesso non coincide col nome della serie locale importata.
    Usato da tutti i salvataggi (stagione/episodio, streaming o download).
  - **Tab Cerca**: all'apertura carica e mostra tutto il catalogo (`search(query: "")`), la
    barra filtra soltanto. Pull-to-refresh ricostruisce il provider (invalida la cache).
  - Il selettore stagione compare solo con >1 stagione; con una sola stagione si mostra
    comunque l'etichetta "Stagione N · M episodi".
  - **Niente riconoscimento sigla/coda in streaming**: confronterebbe fotogrammi di ogni
    episodio via rete. `PlayerViewModel` popola `siblingEpisodes` solo per item locali.
  - Setup Pi: nginx statico su `/mnt/nextcloud_data/SC` con `autoindex_format json` +
    `tailscale serve --https=443`; l'app usa l'URL `*.ts.net` (cert valido ⇒ niente eccezioni ATS).
  - **Locandine ufficiali per film/serie remote** (`Remote/PosterFetcher.swift`): il server del
    Pi non ha metadati, solo file — `HTTPTreeProvider.buildCatalog` valorizza
    `RemoteTitle.posterURL` (già consumato da `SearchResultCard`/`SeriesDetailView` via
    `AsyncImage`, mancava solo chi lo popolasse) interrogando l'**API di ricerca di iTunes**
    (`itunes.apple.com/search`), pubblica e senza chiave/account. ⚠️ **`media=movie` come
    parametro di query restituisce sistematicamente 0 risultati** (comportamento osservato, non
    documentato/garantito da Apple, potrebbe cambiare) — la ricerca va fatta senza filtro
    `media`/`entity` e il tipo giusto (film vs serie) selezionato lato client dal campo `kind` di
    ogni risultato (`feature-movie` / `tv-episode` / `tv-season`). L'artwork di default è
    100×100: l'URL viene ringrandito sostituendo `100x100bb` con `600x900bb` nel path. Risultati
    (trovati E non trovati, per non riprovare titoli assenti da iTunes ad ogni ricostruzione del
    catalogo) tenuti in cache in `Caches/RemotePosters.json` — non Application Support: perderla
    non è un problema, si ricalcola da sola (stesso ragionamento di `fingerprintsDirectory`).
    Risolte a piccoli gruppi concorrenti (6 alla volta) durante la costruzione del catalogo, non
    tutte insieme: eviti di sparare decine di richieste in parallelo per una libreria grande.
    ⚠️ **`AsyncImage` in una griglia a righe di altezza libera (`LazyVGrid`) sfora lo schermo**
    se non gli dai una dimensione esplicita: senza, propone come "ideale" le dimensioni reali
    dell'immagine scaricata (es. 600×900pt della locandina) invece di quelle della cella che la
    ospita — un `.aspectRatio(_, contentMode: .fit)` esterno da solo non basta a contenerla
    (capitato in `SearchResultCard`, il vecchio placeholder `Rectangle` non ne soffriva perché non
    ha una dimensione "naturale" propria). Fix/pattern riusabile: `Utilities/RemotePosterImage.swift`
    avvolge il contenuto in un `GeometryReader` e forza `.frame(width:proxy.size.width,
    height:proxy.size.height)` — nessuna dimensione naturale propria, si comporta come il
    placeholder. Dove il contenitore ha già un `.frame(height:)` esplicito (es. l'header a 200pt
    di `SeriesDetailView`) il problema non si presenta comunque.
    `RemotePosterImage` è anche il punto da cui `ShowCardView`/`MovieCardView`/
    `SeriesDetailView.posterArt` mostrano la locandina (2:3, invece del frame video 16:9) per un
    titolo che viene dal catalogo remoto. ⚠️ **Sta su `MediaItem.isRemoteOrigin`/
    `ShowSummary.hasRemoteOrigin`, non su `isRemote`/`isStreaming`**: la prima versione usava
    `isStreaming` (tutti gli episodi ancora in streaming) e la copertina tornava al frame video
    non appena si scaricava anche un solo episodio — sbagliato, la locandina va tenuta per sempre
    una volta che il titolo è stato aggiunto da Cerca, scaricato o no. `MediaItem.remoteOriginFlag`
    (opzionale ⇒ migrazione automatica) esiste apposta: `RemoteDownloadManager.finalize` crea per
    ogni download un `MediaItem` **locale nuovo e separato** (non converte quello in streaming), e
    quello nuovo lo marca `remoteOrigin: true` così l'origine sopravvive anche quando `isRemote`
    torna false. Per gli item creati già `isRemote` (streaming, mai scaricati) non serve
    valorizzarlo esplicitamente: `isRemoteOrigin` ricade su `remoteOriginFlag ?? isRemote`. Il
    badge "in streaming" invece resta legato a `isRemote`/`isStreaming` come prima (ha senso solo
    finché serve davvero la rete per guardarlo). Per gli episodi/film scaricati PRIMA che
    `remoteOriginFlag` esistesse (a quella data `RemoteDownloadManager.finalize` creava un
    `MediaItem` locale indistinguibile da un import da Files, nessun modo di saperlo col senno di
    poi) — tasto **"Ripara copertine scaricate"** in `RemoteSourceSettingsView`
    (`LibraryMaintenance.backfillRemoteOrigin`): interroga il catalogo del server e marca
    retroattivamente gli item locali il cui showName/title combacia con un titolo del catalogo.
    Best-effort per nome, non per ID: un episodio salvato sotto un nome di serie diverso da quello
    del Pi (vedi "Salva in:"/`effectiveShowName`) non viene riconosciuto.
  - **Copertine scelte dall'utente, salvate sul Pi accanto al contenuto** (2026-09-27): in
    `SeriesDetailView` il pulsante sulla locandina (e per i film il menu contestuale in Cerca,
    `PosterEditor`/`PosterMenuItems` in `RemoteTitleActions.swift`) (iPhone: Foto/File/
    Ripristina; Mac: pulsanti separati, niente `Menu` per il gotcha NSMenu sopra) prende
    un'immagine, la ritaglia al centro a 2:3 e la ridimensiona a max 1000×1500 JPEG
    (`Utilities/PosterImageProcessing`), poi la carica con **PUT** (WebDAV di nginx) tramite
    `RemoteContentProvider.setCustomPoster`. Posizione = convenzione Jellyfin/Kodi, così la
    copertina segue il contenuto (condivisa tra dispositivi, sparisce se si cancella la cartella):
    film → `<nome file video>-poster.jpg` nella stessa cartella; serie → `poster.jpg` nella
    cartella comune a tutti gli episodi se contiene SOLO quella serie, altrimenti
    `<nome serie>-poster.jpg` lì (`HTTPTreeProvider.seriesPosterAnchor`). La scansione raccoglie
    anche i file `poster.*`/`*-poster.*` (jpg/jpeg/png — si possono mettere anche a mano sul Pi)
    e passa l'`mtime` di autoindex come `?v=` nell'URL per non mostrare la versione in cache.
    Vincono su iTunes via `PosterFetcher.overrides`, **sostituiti per intero a ogni costruzione
    del catalogo** (così un titolo tolto dal server perde la copertina) e salvati in
    `Caches/RemotePosterOverrides.json` solo perché le card della libreria (`RemotePosterImage`,
    per nome come prima) la mostrino anche prima che Cerca abbia caricato il catalogo.
    Lato server serve `dav_methods PUT DELETE` in nginx **solo** per i nomi file poster
    (location regex), senza → 405 → `RemoteProviderError.uploadNotSupported`. Le immagini
    remote passano per `Utilities/RemoteImage` (non `AsyncImage`): aggiunge gli header di
    basic-auth del Pi, che `AsyncImage` non permette. Limite: la card della libreria trova la
    copertina per nome, quindi una serie salvata con "Salva in:" sotto un nome diverso da quello
    del Pi non la vede.
  - **Catena locandine automatiche** (`PosterFetcher.automaticPosterURL`), tutte senza chiavi/account:
    1. **Wikipedia riconosce il titolo** (`wikiIdentify`): cerca "<titolo> film"/"serie
       televisiva" su it.wiki (titoli italiani: "Oceania" → "Oceania (film 2026)"), segue il
       `langlinks` alla voce INGLESE, poi prova direttamente en.wiki. Match sul titolo della voce
       senza disambigua; con un anno nel nome vale solo la voce che lo riporta o quella senza
       disambigua, mai un'altra versione datata. Una voce vale come riconoscimento solo se la
       disambigua dice film/serie ("(film 2026)", "(TV series)") o se ha un'immagine a forma di
       locandina: evita "Oceania" il continente.
    2. **IMDb dà la locandina in alta risoluzione** (`fetchIMDb`) cercando il titolo INGLESE
       riconosciuto al punto 1 (+ anno da nome file o disambigua): endpoint dei suggerimenti
       della barra di ricerca del sito, `v3.sg.media-imdb.com/suggestion/<iniziale>/<query>.json`.
       ⚠️ **Non è un'API ufficiale** (quella vera è a pagamento via AWS): può cambiare/sparire,
       l'utente lo sa e l'ha accettato; se fallisce si ricade sui passi successivi. Match: titolo
       normalizzato identico + tipo (`qid` movie/tvMovie o tvSeries/tvMiniSeries) + anno (±1) se
       noto, immagine verticale (≥ 1,2: alcune locandine IMDb sono 4:5). `._V1_.jpg` →
       `._V1_UX1000_.jpg` per averla già a 1000 px di larghezza.
    3. La locandina di Wikipedia della voce riconosciuta: **piccola per regola** (fair use delle
       immagini non libere, ~250×380 all'origine, es. Moana 2026 258×384 — su una card Retina si
       vedeva sgranata: era il motivo per aggiungere IMDb). Serve `pilicense=any`; accettata solo
       se verticale (≥ 1,3). 
    4. iTunes (vedi sotto), artwork chiesto a `1000x1500bb` (per le serie è quadrato, 1000×1000).
    TMDB è stato provato e **tolto su richiesta dell'utente** (richiede registrazione; il modulo
    rifiutava l'indirizzo italiano): non reintrodurlo. User-Agent identificativo obbligatorio per
    Wikimedia (`PosterFetcher.wikimediaUserAgent`, mandato anche da `RemoteImageLoader` per
    `*.wikimedia.org`). Cache con prefisso `v6|`. Verificato il 2026-09-27 sui titoli del Pi:
    tutti da IMDb a ~1000 px, compresi Il Trono di Spade (→ Game of Thrones) e Deep State che con
    Wikipedia/iTunes non avevano nulla. ⚠️ Le riserve (Wikipedia, iTunes) finiscono in cache solo
    se nessuna fonte migliore è **fallita per rete**: bug reale (2026-09-30, prima apertura dell'app
    Mac sandboxata con cache vuota) — IMDb in errore passeggero e Game of Thrones fissato per sempre
    sul pageimage di Wikipedia, che in quel momento era la copertina del videogioco Telltale.
  - **Anno nei titoli dei film remoti**: `FileNameParser.cleanTitle` toglie tutto ciò che sta tra
    parentesi, anche l'anno — `HTTPTreeProvider.movieTitle` lo riaggiunge ("Oceania (2026).mp4" /
    "Oceania.2026.1080p.mp4" → "Oceania (2026)"), perché serve alle fonti delle locandine per
    distinguere un remake dall'originale. Non all'inizio del nome ("1917") e non se è parte del
    titolo ("Blade Runner 2049").
  - ⚠️ **iTunes: un risultato vale solo se il titolo combacia** (`PosterFetcher.candidateNames`,
    confronto normalizzato senza anno tra parentesi; per le serie su `artistName` o
    `collectionName` senza ", Season N"). Conseguenza voluta: i titoli tradotti non si trovano più
    ("Il Trono di Spade" → iTunes USA risponde "Game of Thrones", che prima veniva preso per
    fortuna come primo risultato tv). Provato ad accettarli quando i risultati contengono una sola
    serie: scartato, iTunes restituisce numero/ordine di risultati instabili (con `limit=10`
    Game of Thrones non c'è, con 25 ci sono due serie) e accetterebbe spazzatura ("Moana" →
    *Chibi Tiny Tales*). Per quelli c'è la copertina manuale. Prima si prendeva il primo `feature-movie` qualunque:
    la ricerca iTunes restituisce quasi sempre qualche film ("Oceania" → *The Burned Barns*,
    "Moana" → *A Minecraft Movie*). Chiavi di cache con prefisso versionato (oggi `v6|`) per scartare i
    risultati delle versioni precedenti. Nota: a settembre 2026 la ricerca non trova come film nemmeno titoli
    come *Inception*/*The Matrix* (con o senza `media=movie`), per questo i film li trovano
    Wikipedia + IMDb (sopra); iTunes resta l'ultima riserva, utile soprattutto per le serie.
  - **Miniature reali per episodi/film remoti**: `ThumbnailGenerator` (condiviso con l'import
    locale) prima si fermava subito per gli item `isRemote` (niente file locale ⇒ solo icona
    placeholder). Ora costruisce l'`AVURLAsset` sull'URL remoto con gli stessi header di
    autenticazione usati da `PlayerViewModel.makePlayer` per lo streaming, e lo passa ad
    `AVAssetImageGenerator` esattamente come per un file locale: scarica via richieste Range solo
    i pochi byte del fotogramma richiesto, non l'intero video — non più pesante del collegamento
    al Pi già fatto per lo streaming stesso. Nessun'altra modifica serve perché
    `ThumbnailImageView` rigenera già da sola la miniatura mancante al primo utilizzo (vedi sopra,
    stesso meccanismo pensato per la perdita di Caches): un item remoto aggiunto alla libreria
    ottiene la sua miniatura reale la prima volta che la card viene mostrata in griglia.
    ⚠️ **Bug reale trovato e corretto**: un episodio/film aggiunto alla libreria da remoto
    (`SeriesDetailView.addAllToLibrary`/`RemoteTitleActions.addMovieToLibrary`) ha `duration == 0` finché non
    viene riprodotto almeno una volta (per l'import locale e per il download la durata è già nota
    a questo punto, misurata altrove — qui no). Il calcolo del fotogramma target
    (`duration > 4 ? min(duration * 0.1, 30) : 0`) cadeva quindi sempre a t=0 → quasi sempre nero,
    e ci restava per sempre perché una miniatura già su disco non viene più rigenerata. Fix in
    `generateIfNeeded`: per un item remoto con `duration <= 0`, misura la durata vera
    (`asset.load(.duration)`, stesso `AVURLAsset` con gli header già costruito per il frame) prima
    di scegliere il target, e la scrive anche sul modello (`item.duration =`) così pure la durata
    mostrata prima del primo play si sistema di rimbalzo. Item già aggiunti PRIMA di questo fix e
    con una miniatura nera già in cache non si autoripara da soli (il file esiste già): vanno
    rimossi e riaggiunti alla libreria per rigenerarla.

- **Firma M-Tre / privacy / licenza** (2.3.0, guida `brand/README.md` della repo
  `M-Tre-Consulting/m-tre-site`): `Utilities/Branding.swift` (`MTre`, `BrandFooter`,
  `LegalView`, `LegalSheet`), image set `MTreLogo`. Firma in fondo a `RemoteSourceSettingsView`
  (ultima sezione del `Form`, sotto la riga "Privacy, licenza e contatti") — prima stava in un
  `safeAreaInset(.bottom)` della Libreria senza sfondo e su iPhone il contenuto ci scorreva sotto
  sovrapponendosi; spostata su richiesta dell'utente. ⓘ in toolbar della Libreria su iPhone, voce
  "Privacy, licenza e contatti…" nel menu app su Mac (finestra `Window(id: "legal")`).
  `NSHumanReadableCopyright` su tutti i target. La repo è pubblica con licenza **MIT**: la
  schermata dice MIT, non la licenza proprietaria della guida. L'informativa descrive cosa fa
  davvero l'app (server dell'utente, titoli inviati a Wikipedia/IMDb/iTunes per le locandine):
  se si aggiunge una nuova connessione o un permesso, aggiornarla con la data.
- **Lingue** (2.3.0, come MarkIt): italiano, inglese, spagnolo, francese, tedesco, scelte dalla
  lingua di sistema; tutte le altre ricadono sull'**inglese** (`developmentRegion = en`,
  `sourceLanguage` del catalogo = en). Le **chiavi sono in italiano** nel codice e le traduzioni
  (anche l'italiano) stanno in `Curfs/Localizable.xcstrings`; `Curfs/InfoPlist.xcstrings` traduce
  `NSHumanReadableCopyright`. Entrambi nel gruppo sincronizzato ⇒ in tutti e due i target.
  ⚠️ I testi costruiti come `String` (ternari, funzioni che restituiscono `String`, messaggi
  d'errore, stati) NON vengono tradotti da `Text`/`Label`: vanno scritti con
  `String(localized:)`. I plurali (`%lld episodi`, `%lld stagioni`, …) usano le variazioni
  plural del catalogo. Un testo nuovo va aggiunto al catalogo in tutte e 5 le lingue (Xcode
  aggiunge la chiave da solo quando si builda dall'IDE, ma senza traduzioni). I testi dell'app
  sono generici (nessun riferimento al Pi/tailnet del proprietario): tenerli così.
- **Catalogo vuoto con il Pi a singhiozzo** (2026-10-13): `HTTPTreeProvider.walk` salta le
  sottocartelle che non si lasciano elencare, ma un errore di rete (`.unreachable`) su una di
  queste ora fa fallire tutto il caricamento. Prima veniva saltato anche quello: con la radice
  raggiungibile e le sottocartelle in errore il catalogo risultava vuoto ("0 elementi" anche nel
  test di connessione) e `replaceOverrides([])` cancellava le copertine personalizzate in memoria.
- **Pannello download in Cerca** (2.4.5, `DownloadsOverlay`): solo un tasto rotondo con la freccia
  giù in basso a destra mentre ci sono download attivi; toccato apre un `.popover` di sistema
  (`presentationCompactAdaptation(.popover)` su iPhone) alto quanto le righe, che scorrono dentro
  se non ci stanno (`ViewThatFits`). Prima era una lista a tutta larghezza che copriva la pagina:
  voluto dall'utente così, con l'animazione nativa del popover.
- **Download e fluidità**: `BackgroundDownloadEngine` avvisa la UI dell'avanzamento al massimo
  ogni 0,25 s (il callback `didWriteData` arriva centinaia di volte al secondo e faceva scattare
  lo scorrimento della scheda serie). Per lo stesso motivo in `SeriesDetailView` i download li
  osservano solo `DownloadControl`/`SeasonDownloadButton`, non il `body` della pagina.
- **"Errore TLS" su Mac = Tailscale spento**, non la firma dell'app: senza tailnet il nome
  `*.ts.net` si risolve col DNS pubblico ai frontend di Tailscale (185.40.234.x) che chiudono
  l'handshake (`SSL_ERROR_SYSCALL`, `URLError.secureConnectionFailed`). `HTTPTreeProvider.send`
  traduce gli errori di rete in `RemoteProviderError.unreachable`, con un messaggio che dice di
  accendere Tailscale.

## Non ancora implementato

- Layout dedicato iPad. Sottotitoli esterni (.srt accanto al file): oggi solo le tracce dentro al file.
- Sezione Cerca: altri metadati oltre alla locandina (anno, descrizione — ora solo quello che si
  ricava dai nomi file), auto-avanzamento a cavallo di stagione testato solo con cataloghi piccoli.
