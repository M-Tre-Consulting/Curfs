//
//  ServerDeletion.swift
//  Curfs
//
//  "Elimina dal server": toglie un film, una serie, una stagione o un
//  episodio dal server dei video (DELETE WebDAV, vedi
//  `RemoteContentProvider.deleteFromServer`) e, insieme, dalla libreria di
//  questo dispositivo (download compresi) e dal profilo, così sparisce anche
//  dagli altri dispositivi. Prima per liberare spazio sul server bisognava
//  entrarci a mano.
//
//  Il titolo del server si ritrova per nome nel catalogo (come la scheda
//  serie, `ShowNameMatcher`): un titolo importato da File che sul server non
//  c'è dà "non si trova sul server".
//

import SwiftUI
import SwiftData

extension Notification.Name {
    /// Il contenuto del server è cambiato (qualcosa è stato cancellato):
    /// chi mostra il catalogo lo rilegge.
    static let remoteCatalogChanged = Notification.Name("Curfs.remoteCatalogChanged")
}

struct ServerDeletionRequest: Identifiable {
    enum Scope {
        case movie
        case series
        case season(Int)
        case episode(season: Int, episode: Int)
    }

    let id = UUID()
    /// Nome del film o della serie (in libreria o sul server).
    let name: String
    let scope: Scope
    /// Nome della serie in libreria, se diverso da quello sul server
    /// (es. "Salva in:"): anche quelle voci vanno tolte.
    var localName: String? = nil

    var dialogTitle: String {
        switch scope {
        case .movie, .series:
            return String(localized: "Eliminare \"\(name)\" dal server?")
        case .season(let season):
            return String(localized: "Eliminare la Stagione \(season) di \"\(name)\" dal server?")
        case .episode(let season, let episode):
            let code = String(format: "S%02dE%02d", season, episode)
            return String(localized: "Eliminare \(code) di \"\(name)\" dal server?")
        }
    }
}

@MainActor
enum ServerDeletion {
    /// Si offre solo con un server impostato.
    static var isAvailable: Bool { RemoteSourceStore.current.isConfigured }

    static func perform(_ request: ServerDeletionRequest, modelContext: ModelContext) async throws {
        let provider = RemoteContentProviderRegistry.shared
        let catalog = try await provider.search(query: "")

        let deleted: [URL]
        switch request.scope {
        case .movie:
            let movies = catalog.filter { $0.kind == .movie }
            guard let title = movies.first(where: { $0.name.caseInsensitiveCompare(request.name) == .orderedSame })
                    ?? movies.first(where: { ShowNameMatcher.normalized($0.name) == ShowNameMatcher.normalized(request.name) })
            else { throw RemoteProviderError.notOnServer }
            deleted = try await provider.deleteFromServer(title, season: nil, episode: nil)
        case .series, .season, .episode:
            let series = catalog.filter { $0.kind == .series }
            guard let match = ShowNameMatcher.bestMatch(for: request.name, in: series.map(\.name)),
                  let title = series.first(where: { $0.name == match })
            else { throw RemoteProviderError.notOnServer }
            switch request.scope {
            case .season(let season):
                deleted = try await provider.deleteFromServer(title, season: season, episode: nil)
            case .episode(let season, let number):
                let seasons = try await provider.seasons(for: title)
                guard let ep = seasons.first(where: { $0.number == season })?.episodes.first(where: { $0.number == number })
                else { throw RemoteProviderError.notOnServer }
                deleted = try await provider.deleteFromServer(title, season: season, episode: ep)
            default:
                deleted = try await provider.deleteFromServer(title, season: nil, episode: nil)
            }
        }

        // Dalla libreria (e quindi dal profilo): le voci di quel contenuto,
        // scaricate o in streaming.
        let urls = Set(deleted.map(\.absoluteString))
        let items = (try? modelContext.fetch(FetchDescriptor<MediaItem>())) ?? []
        for item in items where matches(item, request) || item.remoteURLString.map(urls.contains) == true {
            LibraryMaintenance.delete(item, modelContext: modelContext, removeFromProfile: true)
        }
        NotificationCenter.default.post(name: .remoteCatalogChanged, object: nil)
    }

    private static func matches(_ item: MediaItem, _ request: ServerDeletionRequest) -> Bool {
        let keys = Set([request.name, request.localName].compactMap { $0 }.map(ShowNameMatcher.normalized))
        switch request.scope {
        case .movie:
            return item.kind == .movie && keys.contains(ShowNameMatcher.normalized(item.title))
        case .series, .season, .episode:
            guard item.kind == .episode, let show = item.showName,
                  keys.contains(ShowNameMatcher.normalized(show)) else { return false }
            if case .season(let season) = request.scope { return (item.seasonNumber ?? 1) == season }
            if case .episode(let season, let episode) = request.scope {
                return (item.seasonNumber ?? 1) == season && item.episodeNumber == episode
            }
            return true
        }
    }
}

/// Conferma + esecuzione + eventuale errore, uguale ovunque si offra.
private struct ServerDeletionModifier: ViewModifier {
    @Binding var request: ServerDeletionRequest?
    var onDeleted: (ServerDeletionRequest) -> Void

    @Environment(\.modelContext) private var modelContext
    @State private var working = false
    @State private var error: String?

    func body(content: Content) -> some View {
        content
            .confirmationDialog(
                request?.dialogTitle ?? "",
                isPresented: Binding(get: { request != nil }, set: { if !$0 { request = nil } }),
                titleVisibility: .visible,
                presenting: request
            ) { pending in
                Button("Elimina dal server", role: .destructive) { run(pending) }
                Button("Annulla", role: .cancel) { request = nil }
            } message: { _ in
                Text("Il file viene cancellato dal server e tolto da tutti i dispositivi, download compresi. Non si può annullare.")
            }
            .overlay {
                if working {
                    ZStack {
                        Color.black.opacity(0.35).ignoresSafeArea()
                        ProgressView().controlSize(.large)
                    }
                }
            }
            .alert("Elimina dal server", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
                Button("OK", role: .cancel) { }
            } message: {
                Text(error ?? "")
            }
    }

    private func run(_ pending: ServerDeletionRequest) {
        request = nil
        working = true
        Task { @MainActor in
            defer { working = false }
            do {
                try await ServerDeletion.perform(pending, modelContext: modelContext)
                onDeleted(pending)
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

extension View {
    /// Aggancia la conferma di "Elimina dal server" a `request`.
    func serverDeletion(_ request: Binding<ServerDeletionRequest?>,
                        onDeleted: @escaping (ServerDeletionRequest) -> Void = { _ in }) -> some View {
        modifier(ServerDeletionModifier(request: request, onDeleted: onDeleted))
    }
}

/// Voce di menu "Elimina dal server" (rossa, cestino con la nuvola).
struct ServerDeletionMenuButton: View {
    let action: () -> Void

    var body: some View {
        if ServerDeletion.isAvailable {
            Button(role: .destructive, action: action) {
                Label("Elimina dal server", systemImage: "xmark.bin")
            }
        }
    }
}
