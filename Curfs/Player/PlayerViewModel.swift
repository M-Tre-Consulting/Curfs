//
//  PlayerViewModel.swift
//  Curfs
//
//  Incapsula l'AVPlayer e tutto lo stato del player: play/pausa, avanzamento,
//  salvataggio periodico della posizione su SwiftData, riconoscimento
//  dell'episodio successivo nella stessa serie.
//

import Foundation
@preconcurrency import AVFoundation
import SwiftData
import SwiftUI

@MainActor
@Observable
final class PlayerViewModel {
    let item: MediaItem
    let player: AVPlayer
    /// La libreria con cui è stato aperto (episodio successivo), tenuta qui
    /// per riaprire il player dal Picture-in-Picture.
    let library: [MediaItem]
    var nextEpisode: MediaItem?

    var isPlaying = false
    var currentTime: Double = 0
    var duration: Double = 0
    var isScrubbing = false
    var controlsVisible = true
    var showNextEpisodePrompt = false
    var didFinish = false
    var playbackRate: Double = 1.0
    var isLandscape = false
    var isInIntro = false
    var isInCredits = false

    /// Tracce audio e sottotitoli contenute nel file (vuote se non ce ne
    /// sono, o se ce n'è una sola audio: allora non c'è niente da scegliere).
    struct TrackChoice: Identifiable, Hashable {
        let id: Int
        let name: String
    }
    private(set) var audioTracks: [TrackChoice] = []
    private(set) var subtitleTracks: [TrackChoice] = []
    private(set) var selectedAudioTrack: Int?
    /// nil = sottotitoli disattivati.
    private(set) var selectedSubtitleTrack: Int?
    @ObservationIgnored private var audioGroup: AVMediaSelectionGroup?
    @ObservationIgnored private var audioOptions: [AVMediaSelectionOption] = []
    @ObservationIgnored private var subtitleGroup: AVMediaSelectionGroup?
    @ObservationIgnored private var subtitleOptions: [AVMediaSelectionOption] = []

    /// Finché la durata reale non è nota, lo slider non è affidabile: uno
    /// scrub in quella finestra finirebbe per cercare una posizione quasi a
    /// zero (perché il range dello slider sarebbe anch'esso quasi a zero).
    var isDurationReady: Bool { duration >= 1 }

    private var modelContext: ModelContext?
    private var timeObserverToken: Any?
    private var endObserver: NSObjectProtocol?
    private var hideControlsTask: Task<Void, Never>?
    private var introCreditsTask: Task<Void, Never>?
    private var lastSavedAt: Date = .distantPast
    private var statusObservation: NSKeyValueObservation?
    /// "Annulla" sul pannello dell'episodio successivo: non riproporlo
    /// finché non si torna indietro fuori dagli ultimi secondi.
    private var nextPromptDismissed = false

    /// Altri episodi della stessa serie, ordinati per vicinanza a questo:
    /// usati da IntroCreditsAnalyzer per riconoscere sigla/coda per davvero,
    /// confrontando i fotogrammi invece di indovinare dal timing.
    private let siblingEpisodes: [MediaItem]
    private let introCreditsAnalyzer = IntroCreditsAnalyzer()
    private var detectedIntroRange: ClosedRange<Double>?
    private var detectedCreditsRange: ClosedRange<Double>?

    private static let playbackRateDefaultsKey = "Curfs.playbackRate"
    /// Lingua audio scelta l'ultima volta (vedi `audioPreferenceKey`): vale
    /// per tutti i video, così un episodio in italiano resta in italiano.
    private static let audioLanguageDefaultsKey = "Curfs.audioLanguage"
    @ObservationIgnored private var selectionObserver: NSObjectProtocol?

    private static let controlsAnimation = Animation.spring(response: 0.42, dampingFraction: 0.82)
    /// Più rapida e senza rimbalzo: usata solo quando i controlli
    /// appaiono/spariscono insieme alla rotazione fisica dello schermo
    /// (gestita da UIKit, non tunabile), per restare "in sincrono" con
    /// quella invece di seguirla in ritardo con la molla più lenta di sopra.
    private static let orientationControlsAnimation = Animation.easeOut(duration: 0.22)

    init(item: MediaItem, library: [MediaItem]) {
        self.item = item
        self.library = library
        self.player = Self.makePlayer(for: item)
        self.duration = item.duration
        self.nextEpisode = Self.findNext(after: item, in: library)

        // Il riconoscimento sigla/coda confronta fotogrammi reali tra episodi:
        // per lo streaming vorrebbe dire scaricare frame di ogni episodio via
        // rete. Lo facciamo solo per la libreria locale.
        self.siblingEpisodes = Self.siblingEpisodes(of: item, in: library)

        let savedRate = UserDefaults.standard.double(forKey: Self.playbackRateDefaultsKey)
        self.playbackRate = savedRate > 0 ? savedRate : 1.0
    }

    /// Altri episodi locali della stessa serie, ordinati per vicinanza a
    /// `item` (l'episodio prima/dopo per primi). Vuoto per film o item in
    /// streaming. Condiviso tra il player e il pre-calcolo del "salta intro".
    static func siblingEpisodes(of item: MediaItem, in library: [MediaItem]) -> [MediaItem] {
        guard item.kind == .episode, !item.isRemote, let show = item.showName else { return [] }
        return library
            .filter { $0.kind == .episode && !$0.isRemote && $0.showName == show && $0.id != item.id }
            .sorted { distance($0, from: item) < distance($1, from: item) }
    }

    /// Costruisce l'AVPlayer: per un item locale dal file, per un item in
    /// streaming da un `AVURLAsset` remoto con gli header di autenticazione
    /// del server (necessari a ogni richiesta Range che il player fa da solo).
    private static func makePlayer(for item: MediaItem) -> AVPlayer {
        let player: AVPlayer
        if item.isRemote {
            let headers = RemoteSourceStore.current.authHeaders
            let options: [String: Any] = headers.isEmpty
                ? [:]
                : ["AVURLAssetHTTPHeaderFieldsKey": headers]
            let asset = AVURLAsset(url: item.playbackURL, options: options)
            let playerItem = AVPlayerItem(asset: asset)
            // Streaming dal Pi: bufferizza avanti con abbondanza (i file sono
            // ~5-15 Mbit/s e la banda non è un problema) così un intoppo
            // momentaneo del server o della rete non diventa uno stallo
            // visibile. Il player scarica comunque solo ciò che gli serve.
            playerItem.preferredForwardBufferDuration = 60
            player = AVPlayer(playerItem: playerItem)
        } else {
            player = AVPlayer(url: item.playbackURL)
        }
        // Meglio attendere di avere buffer a sufficienza che partire e
        // singhiozzare (è già il default, lo fissiamo per non perderlo).
        player.automaticallyWaitsToMinimizeStalling = true
        // La traccia audio la decide chi guarda (vedi applyPreferredAudio):
        // con la scelta automatica iOS segue la lingua del telefono e rimette
        // l'inglese sopra l'italiano scelto l'ultima volta.
        player.appliesMediaSelectionCriteriaAutomatically = false
        // Niente AirPlay "video": i file locali stanno nella sandbox (non
        // raggiungibili dal ricevitore) e gli header di auth dello streaming non
        // verrebbero propagati alla TV — in entrambi i casi il ricevitore resta
        // in caricamento infinito. Per vedere i contenuti in TV si usa la
        // duplicazione schermo da Centro di Controllo: con l'external playback
        // disattivato il player resta un normale video mirrorato invece di
        // provare a delegare la riproduzione al dispositivo esterno.
        player.allowsExternalPlayback = false
        return player
    }

    /// "Distanza" in episodi tra due elementi della stessa serie, per
    /// preferire il confronto con gli episodi più vicini (di solito
    /// condividono la stessa sigla anche quando cambia tra una stagione e
    /// l'altra).
    private static func distance(_ a: MediaItem, from b: MediaItem) -> Int {
        let seasonDelta = abs((a.seasonNumber ?? 0) - (b.seasonNumber ?? 0)) * 1000
        let episodeDelta = abs((a.episodeNumber ?? 0) - (b.episodeNumber ?? 0))
        return seasonDelta + episodeDelta
    }

    func attach(modelContext: ModelContext) {
        self.modelContext = modelContext
    }

    private var hasStarted = false
    @ObservationIgnored private var lastSavedPosition: Double = 0
    @ObservationIgnored private var lastSavedFinished = false

    func start() {
        // Riaprendo il player dal Picture-in-Picture è già avviato.
        guard !hasStarted else { return }
        hasStarted = true
        activateAudioSession()

        // Prima di tutto il resto: se non è già in cache, l'analisi della
        // sigla è la cosa più lenta e deve partire il prima possibile per
        // avere una speranza di essere pronta prima che la sigla finisca.
        if !siblingEpisodes.isEmpty {
            analyzeIntroCredits()
            prewarmNextEpisode()
        }
        loadServerIntroCredits()

        let interval = CMTime(seconds: 0.25, preferredTimescale: 600)
        timeObserverToken = player.addPeriodicTimeObserver(forInterval: interval, queue: .main) { [weak self] time in
            Task { @MainActor in self?.handleTick(time) }
        }
        endObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemDidPlayToEndTime, object: player.currentItem, queue: .main
        ) { [weak self] _ in
            Task { @MainActor in self?.handleReachedEnd() }
        }
        // Il player può mettersi in pausa da solo (app in background,
        // chiamata, cuffie staccate, controlli nativi su Mac): senza questo
        // l'interfaccia restava su "in riproduzione" e serviva un tocco a vuoto.
        statusObservation = player.observe(\.timeControlStatus, options: [.new]) { [weak self] _, _ in
            Task { @MainActor in self?.syncPlayingState() }
        }

        if !isDurationReady {
            resolveDuration()
        }
        loadMediaSelections()

        let resumeAt = item.playbackPosition
        lastSavedPosition = resumeAt
        lastSavedFinished = item.isFinished
        if resumeAt > 3, duration <= 0 || resumeAt < duration - 5 {
            player.seek(to: CMTime(seconds: resumeAt, preferredTimescale: 600))
            currentTime = resumeAt
        }
        play()
        scheduleAutoHide()
    }

    /// `resetOrientation`: `false` quando si passa all'episodio successivo
    /// (vedi PlayerView.playNext) per non forzare il verticale a metà
    /// transizione — la rotazione corrente deve restare quella che era.
    func stop(resetOrientation: Bool = true) {
        if let token = timeObserverToken { player.removeTimeObserver(token) }
        timeObserverToken = nil
        if let endObserver { NotificationCenter.default.removeObserver(endObserver) }
        endObserver = nil
        if let selectionObserver { NotificationCenter.default.removeObserver(selectionObserver) }
        selectionObserver = nil
        statusObservation?.invalidate()
        statusObservation = nil
        hideControlsTask?.cancel()
        introCreditsTask?.cancel()
        player.pause()
        persistProgress(force: true)
        deactivateAudioSession()
        if resetOrientation { self.resetOrientation() }
    }

    /// Confronta i fotogrammi di questo episodio con quelli di un paio di
    /// altri della stessa serie per riconoscere per davvero il tratto in
    /// comune (sigla o titoli di coda). Gira in background: se l'episodio
    /// non è ancora stato analizzato per gli altri, la prima volta richiede
    /// qualche secondo, poi il risultato resta in cache su disco.
    private func analyzeIntroCredits() {
        introCreditsTask?.cancel()
        let episode = item
        introCreditsTask = Task { [weak self] in
            guard let self else { return }
            IntroAnalysisStatus.shared.begin(episode.id)
            let result = await self.introCreditsAnalyzer.analyze(item: self.item, siblings: self.siblingEpisodes)
            guard !Task.isCancelled else {
                IntroAnalysisStatus.shared.abandon(episode.id)
                return
            }
            // L'analisi locale vince su quella del server; se qui non ha
            // trovato niente resta quella del server (se c'è).
            self.localIntroResolved = true
            if result.introRange != nil || result.creditsRange != nil || self.detectedIntroRange == nil {
                self.detectedIntroRange = result.introRange
                self.detectedCreditsRange = result.creditsRange
            }
            IntroAnalysisStatus.shared.finish(episode.id, foundIntro: result.introRange != nil)
        }
    }

    /// Sigla/coda calcolate dal server dei video (ServerIntroIndex): l'unica
    /// fonte in streaming; per i file locali vale solo finché l'analisi qui
    /// non ha risposto.
    @ObservationIgnored private var localIntroResolved = false
    private func loadServerIntroCredits() {
        guard item.kind == .episode, RemoteSourceStore.current.baseURL != nil else { return }
        let episode = item
        Task { [weak self] in
            guard let ranges = await ServerIntroIndex.shared.ranges(for: episode), let self,
                  self.item.id == episode.id else { return }
            if self.localIntroResolved, self.detectedIntroRange != nil || self.detectedCreditsRange != nil { return }
            self.detectedIntroRange = ranges.intro
            self.detectedCreditsRange = ranges.credits
        }
    }

    /// Mentre si guarda questo episodio, porta in testa alla coda di analisi
    /// il prossimo: così quando si passa oltre (binge watching) il "salta
    /// intro" è già pronto. Non dipende dal player: chiuderlo non interrompe
    /// l'analisi a metà.
    private func prewarmNextEpisode() {
        guard let next = nextEpisode, !next.isRemote else { return }
        IntroAnalysisQueue.shared.prioritize([next])
    }

    /// L'audio deve sentirsi sempre, anche con la levetta dello squillo su
    /// silenzioso: la categoria .playback è pensata esattamente per questo
    /// (è quella che usano tutte le app di video/musica).
    private func activateAudioSession() {
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playback, mode: .moviePlayback)
        try? session.setActive(true)
        #endif
        // Su macOS non esiste AVAudioSession: il sistema gestisce la sessione
        // audio da solo, non serve nessuna richiesta esplicita.
    }

    private func deactivateAudioSession() {
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
    }

    /// Riprova più volte a leggere la durata reale del video: su alcuni file,
    /// subito dopo l'import, la prima lettura può fallire o tornare 0 in modo
    /// transitorio. Finché non troviamo un valore attendibile, lo slider
    /// resta disabilitato (vedi isDurationReady) per non permettere scrub
    /// finiti quasi a zero.
    private func resolveDuration() {
        Task { [weak self] in
            guard let self else { return }
            for attempt in 0..<6 {
                if Task.isCancelled { return }
                if let asset = self.player.currentItem?.asset,
                   let seconds = try? await asset.load(.duration).seconds,
                   seconds.isFinite, seconds >= 1 {
                    self.duration = seconds
                    self.item.duration = seconds
                    self.onDurationResolved()
                    return
                }
                if let seconds = self.player.currentItem?.duration.seconds,
                   seconds.isFinite, seconds >= 1 {
                    self.duration = seconds
                    self.item.duration = seconds
                    self.onDurationResolved()
                    return
                }
                if attempt < 5 {
                    try? await Task.sleep(for: .milliseconds(300))
                }
            }
        }
    }

    /// L'analisi "salta intro" ha bisogno della durata reale dell'episodio
    /// (e dei vicini). Se al momento del play la durata non era ancora nota
    /// — tipico appena dopo l'import — il primo tentativo torna a vuoto e il
    /// pulsante non compare "alla prima": appena la durata è disponibile
    /// rilanciamo l'analisi una volta.
    private var didRetryIntroAnalysis = false
    private func onDurationResolved() {
        guard !didRetryIntroAnalysis,
              !siblingEpisodes.isEmpty,
              detectedIntroRange == nil,
              detectedCreditsRange == nil,
              isDurationReady else { return }
        didRetryIntroAnalysis = true
        analyzeIntroCredits()
        prewarmNextEpisode()
    }

    func togglePlayPause() {
        isPlaying ? pause() : play()
    }

    func play() {
        player.rate = Float(playbackRate)
        isPlaying = true
        scheduleAutoHide()
    }

    private func syncPlayingState() {
        switch player.timeControlStatus {
        case .paused where isPlaying:
            isPlaying = false
            hideControlsTask?.cancel()
            withAnimation(Self.controlsAnimation) { controlsVisible = true }
            persistProgress(force: true)
        case .playing where !isPlaying:
            isPlaying = true
            scheduleAutoHide()
        default:
            break
        }
    }

    private func loadMediaSelections() {
        guard let playerItem = player.currentItem else { return }
        let asset = playerItem.asset
        Task { [weak self] in
            let audible = try? await asset.loadMediaSelectionGroup(for: .audible)
            let legible = try? await asset.loadMediaSelectionGroup(for: .legible)
            guard let self else { return }
            if let audible, audible.options.count > 1 {
                self.audioGroup = audible
                self.audioOptions = audible.options
                self.audioTracks = audible.options.enumerated().map { TrackChoice(id: $0.offset, name: $0.element.displayName) }
            }
            if let legible {
                // I sottotitoli "forzati" (solo i cartelli in lingua straniera)
                // li gestisce il sistema da solo: non sono una scelta.
                let options = AVMediaSelectionGroup.mediaSelectionOptions(
                    from: legible.options, withoutMediaCharacteristics: [.containsOnlyForcedSubtitles]
                )
                if !options.isEmpty {
                    self.subtitleGroup = legible
                    self.subtitleOptions = options
                    self.subtitleTracks = options.enumerated().map { TrackChoice(id: $0.offset, name: $0.element.displayName) }
                }
            }
            self.applyPreferredAudio()
            self.refreshSelectedTracks()
            self.observeSelectionChanges()
            // Nomi veri al posto di "Lingua sconosciuta" (vedi SubtitleLabeler).
            if !self.subtitleOptions.isEmpty {
                let names = await SubtitleLabeler.names(for: self.subtitleOptions, asset: asset)
                // Le tracce vuote spariscono; gli id restano gli indici in subtitleOptions.
                self.subtitleTracks = names.enumerated().compactMap { index, name in
                    name.map { TrackChoice(id: index, name: $0) }
                }
            }
        }
    }

    private func refreshSelectedTracks() {
        guard let selection = player.currentItem?.currentMediaSelection else { return }
        if let audioGroup, let option = selection.selectedMediaOption(in: audioGroup) {
            selectedAudioTrack = audioOptions.firstIndex(of: option)
        }
        if let subtitleGroup {
            selectedSubtitleTrack = selection.selectedMediaOption(in: subtitleGroup).flatMap { subtitleOptions.firstIndex(of: $0) }
        }
    }

    func selectAudioTrack(_ index: Int) {
        guard let audioGroup, audioOptions.indices.contains(index) else { return }
        player.currentItem?.select(audioOptions[index], in: audioGroup)
        selectedAudioTrack = index
        UserDefaults.standard.set(Self.audioPreferenceKey(audioOptions[index]), forKey: Self.audioLanguageDefaultsKey)
        scheduleAutoHide()
    }

    /// La lingua audio è una preferenza di chi guarda, non del singolo file:
    /// AVPlayer di suo riparte sempre dalla traccia predefinita del file.
    private func applyPreferredAudio() {
        guard let audioGroup, let item = player.currentItem,
              let saved = UserDefaults.standard.string(forKey: Self.audioLanguageDefaultsKey) else { return }
        let keys = audioOptions.map(Self.audioPreferenceKey)
        let index = keys.firstIndex(of: saved)
            ?? Self.primaryLanguage(saved).flatMap { wanted in keys.firstIndex { Self.primaryLanguage($0) == wanted } }
        guard let index, item.currentMediaSelection.selectedMediaOption(in: audioGroup) != audioOptions[index] else { return }
        item.select(audioOptions[index], in: audioGroup)
    }

    /// Su Mac la traccia si sceglie dal menu di AVPlayerView, che non passa
    /// da `selectAudioTrack`: la scelta va ricordata lo stesso. Su iPhone no:
    /// lì si salva solo quello che sceglie chi guarda, mai un cambio deciso
    /// dal sistema.
    private func observeSelectionChanges() {
        #if os(macOS)
        guard selectionObserver == nil, audioGroup != nil, let item = player.currentItem else { return }
        selectionObserver = NotificationCenter.default.addObserver(
            forName: AVPlayerItem.mediaSelectionDidChangeNotification, object: item, queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                guard let self, let audioGroup = self.audioGroup,
                      let option = self.player.currentItem?.currentMediaSelection.selectedMediaOption(in: audioGroup) else { return }
                UserDefaults.standard.set(Self.audioPreferenceKey(option), forKey: Self.audioLanguageDefaultsKey)
                self.refreshSelectedTracks()
            }
        }
        #endif
    }

    /// "lang:it" se la traccia dichiara la lingua, sennò il suo nome
    /// (tracce `und`: resta almeno la scelta tra file con gli stessi nomi).
    private static func audioPreferenceKey(_ option: AVMediaSelectionOption) -> String {
        if let tag = option.extendedLanguageTag, !tag.isEmpty, tag != "und" { return "lang:" + tag }
        if let id = option.locale?.identifier, !id.isEmpty, id != "und" { return "lang:" + id }
        return "name:" + option.displayName
    }

    /// "lang:it-IT" → "it", per far combaciare "it" e "it-IT".
    private static func primaryLanguage(_ key: String) -> String? {
        guard key.hasPrefix("lang:") else { return nil }
        return key.dropFirst(5).split(whereSeparator: { $0 == "-" || $0 == "_" }).first.map { $0.lowercased() }
    }

    func selectSubtitleTrack(_ index: Int?) {
        guard let subtitleGroup else { return }
        let option = index.flatMap { subtitleOptions.indices.contains($0) ? subtitleOptions[$0] : nil }
        player.currentItem?.select(option, in: subtitleGroup)
        selectedSubtitleTrack = index
        scheduleAutoHide()
    }

    func setPlaybackRate(_ rate: Double) {
        playbackRate = rate
        if isPlaying { player.rate = Float(rate) }
        UserDefaults.standard.set(rate, forKey: Self.playbackRateDefaultsKey)
        scheduleAutoHide()
    }

    /// Tiene i controlli visibili (es. menu velocità aperto) finché non si
    /// sceglie qualcosa o si tocca di nuovo il video.
    func holdControls() {
        hideControlsTask?.cancel()
    }

    func pause() {
        player.pause()
        isPlaying = false
        hideControlsTask?.cancel()
        withAnimation(Self.controlsAnimation) { controlsVisible = true }
    }

    func skip(by delta: Double) {
        let upperBound = duration > 0 ? duration : currentTime + max(delta, 0)
        let target = max(0, min(currentTime + delta, upperBound))
        seek(to: target)
    }

    func seek(to seconds: Double) {
        currentTime = seconds
        player.seek(to: CMTime(seconds: seconds, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
    }

    func beginScrubbing() {
        isScrubbing = true
        hideControlsTask?.cancel()
    }

    func endScrubbing(to seconds: Double) {
        // Se la durata non è ancora affidabile, ignoriamo lo scrub invece di
        // cercare una posizione quasi-zero (vedi isDurationReady).
        if isDurationReady {
            seek(to: seconds)
        }
        isScrubbing = false
        scheduleAutoHide()
    }

    func toggleControls() {
        withAnimation(Self.controlsAnimation) {
            controlsVisible.toggle()
        }
        if controlsVisible { scheduleAutoHide() }
    }

    func dismissNextEpisodePrompt() {
        nextPromptDismissed = true
        withAnimation(.spring(response: 0.4, dampingFraction: 0.85)) {
            showNextEpisodePrompt = false
        }
    }

    /// Salta la sigla iniziale, se ne è stata riconosciuta una per davvero
    /// (confronto con altri episodi, vedi IntroCreditsAnalyzer).
    /// Piccolo cuscinetto oltre il bordo rilevato: la coda della sigla
    /// (dissolvenza in entrata, cartello col titolo dell'episodio) non combacia
    /// tra episodi e non viene rilevata, quindi il bordo "vero" è qualche
    /// frazione di secondo più avanti. Meglio entrare di un attimo nella scena
    /// che lasciare un residuo di sigla.
    private let skipIntroPad: Double = 1.2

    func skipIntro() {
        guard let range = detectedIntroRange else { return }
        let cap = duration > 0 ? duration - 1 : range.upperBound + skipIntroPad
        seek(to: min(range.upperBound + skipIntroPad, cap))
    }

    /// Ruota manualmente il player: utile con il blocco di rotazione attivo,
    /// perché una richiesta esplicita dell'app lo scavalca comunque.
    /// Comportamento dopo la rotazione:
    /// - se si torna in verticale, i controlli riappaiono sempre;
    /// - se si passa in orizzontale, riappaiono solo se il video è in pausa,
    ///   altrimenti restano nascosti (nessun timer, nessun "riappaiono da
    ///   soli"): da lì in poi torna il normale tap per mostrarli/nasconderli.
    func toggleOrientation() {
        #if os(iOS)
        isLandscape.toggle()
        hideControlsTask?.cancel()
        let shouldShowControls = !isLandscape || !isPlaying
        withAnimation(Self.orientationControlsAnimation) { controlsVisible = shouldShowControls }
        if controlsVisible { scheduleAutoHide() }
        OrientationController.requestOrientation(isLandscape ? .landscape : .portrait)
        #endif
        // Su Mac non esiste un concetto di rotazione: la finestra è sempre
        // "orizzontale" e ridimensionabile, i controlli sono quelli nativi
        // di AVKit (vedi MacPlayerView), non c'è nulla da forzare qui.
    }

    func resetOrientation() {
        #if os(iOS)
        guard isLandscape else { return }
        isLandscape = false
        OrientationController.requestOrientation(.portrait)
        #endif
    }

    private func handleTick(_ time: CMTime) {
        guard !isScrubbing else { return }
        let seconds = time.seconds
        guard seconds.isFinite else { return }
        // Solo currentTime cambia a ogni tick (lo legge solo PlayerTimeBar).
        // Il minutaggio dell'episodio in libreria si scrive al salvataggio
        // (persistProgress, ogni 5 s): scritto qui, 4 volte al secondo, faceva
        // ridisegnare le schermate della libreria rimaste sotto il player e
        // tutto scattava (menu e pannelli che scorrono) mentre il video andava.
        // Allo stesso modo gli altri valori osservati si assegnano solo se
        // cambiano: anche un'assegnazione uguale fa ridisegnare chi li legge.
        currentTime = seconds

        // Piccolo anticipo sul bordo iniziale: se l'analisi finisce mentre la
        // sigla è già partita, il pulsante compare comunque subito invece di
        // "mancare il treno".
        let inIntro = detectedIntroRange.map { seconds >= $0.lowerBound - 5 && seconds <= $0.upperBound } ?? false
        if inIntro != isInIntro { isInIntro = inIntro }

        let inCredits = detectedCreditsRange?.contains(seconds) ?? false
        if inCredits, !isInCredits {
            // Appena entrati nei titoli di coda: da qui in poi non avrebbe
            // senso "continuare a guardare", quindi l'episodio conta già
            // come visto ai fini della libreria (senza toccare didFinish,
            // riservato al vero e proprio raggiungimento della fine).
            item.isFinished = true
        } else if !inCredits, item.isFinished, !didFinish {
            // L'utente è tornato indietro rispetto ai titoli di coda (es.
            // con lo scrubber): l'episodio torna "in corso" a tutti gli effetti.
            item.isFinished = false
        }
        if inCredits != isInCredits { isInCredits = inCredits }

        // Prima il pannello ricompariva al tick successivo all'"Annulla", e
        // tornando indietro con lo slider restava aperto col countdown attivo.
        // Con i titoli di coda riconosciuti compare appena iniziano (come
        // Netflix), altrimenti negli ultimi 20 secondi.
        let inLastSeconds = duration > 20 && duration - seconds < 20
        let inPromptWindow = nextEpisode != nil && (inCredits || inLastSeconds)
        if inPromptWindow, !showNextEpisodePrompt, !nextPromptDismissed {
            withAnimation(.spring(response: 0.4, dampingFraction: 0.85)) {
                showNextEpisodePrompt = true
            }
        } else if !inPromptWindow {
            nextPromptDismissed = false
            if showNextEpisodePrompt {
                withAnimation(.spring(response: 0.4, dampingFraction: 0.85)) {
                    showNextEpisodePrompt = false
                }
            }
        }
        persistProgress(force: false)
    }

    private func handleReachedEnd() {
        isPlaying = false
        item.isFinished = true
        item.playbackPosition = 0
        // Prima di persistProgress: finito, la posizione resta 0 (non la fine).
        didFinish = true
        persistProgress(force: true)
    }

    private func persistProgress(force: Bool) {
        guard force || Date.now.timeIntervalSince(lastSavedAt) > 5 else { return }
        lastSavedAt = .now
        // "Guardato adesso" solo se il video si è mosso davvero dall'ultimo
        // salvataggio. Prima chiudere un player rimasto in pausa per ore
        // segnava la vecchia posizione come la più recente, e cancellava
        // quello che intanto si era guardato su un altro dispositivo.
        let position = didFinish ? -1 : currentTime
        guard abs(position - lastSavedPosition) >= 1 || item.isFinished != lastSavedFinished else { return }
        lastSavedPosition = position
        lastSavedFinished = item.isFinished
        if !didFinish { item.playbackPosition = currentTime }
        item.lastPlayedAt = .now
        // Un item in streaming aperto dalla sezione Cerca non è ancora in un
        // contesto SwiftData: lo inseriamo solo quando c'è qualcosa da
        // ricordare davvero (un minimo di avanzamento, o l'averlo finito),
        // così "Continua a guardare" funziona senza intasare la libreria di
        // titoli solo sfiorati.
        if item.modelContext == nil {
            guard item.playbackPosition > 5 || item.isFinished else { return }
            modelContext?.insert(item)
        }
        try? modelContext?.save()
        // Minutaggio sul profilo (server): ogni ~30 s, subito a pausa/chiusura.
        ProfileSync.shared.playbackProgressChanged(force: force)
    }

    private func scheduleAutoHide() {
        hideControlsTask?.cancel()
        hideControlsTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(3))
            guard let self, !Task.isCancelled, self.isPlaying, !self.isScrubbing else { return }
            withAnimation(Self.controlsAnimation) { self.controlsVisible = false }
        }
    }

    static func findNext(after item: MediaItem, in library: [MediaItem]) -> MediaItem? {
        guard item.kind == .episode,
              let show = item.showName,
              let season = item.seasonNumber,
              let episode = item.episodeNumber else { return nil }

        // Se lo stesso episodio c'è sia scaricato sia in streaming, il file
        // scaricato prima: non dipende dall'ordine della libreria.
        let sameShow = library
            .filter { $0.kind == .episode && $0.showName == show }
            .sorted { !$0.isRemote && $1.isRemote }
        if let next = sameShow.first(where: { $0.seasonNumber == season && $0.episodeNumber == episode + 1 }) {
            return next
        }
        let laterSeasons = sameShow.filter { ($0.seasonNumber ?? 0) > season }
        return laterSeasons.sorted {
            ($0.seasonNumber ?? 0, $0.episodeNumber ?? 0, $0.isRemote ? 1 : 0) < ($1.seasonNumber ?? 0, $1.episodeNumber ?? 0, $1.isRemote ? 1 : 0)
        }.first
    }
}
