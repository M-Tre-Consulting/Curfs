//
//  TVPlayback.swift
//  Curfs
//
//  "Ehi Siri, avvia … su Curfs": dall'iPhone o dall'HomePod si accende la TV
//  e parte il titolo. Qui si lascia solo la richiesta sul server
//  (`.curfs/play.json`: titolo + profilo); ad accendere la TV ci pensa
//  `tv/server/curfs-siri.py`, e Curfs TV (`tv/app/js/remote.js`) riprende
//  da dove quel profilo era rimasto.
//

import AppIntents
import Foundation

/// Un titolo del server, da solo o "con" un profilo. Titolo e profilo stanno
/// insieme perché le frasi di Siri accettano un solo parametro.
nonisolated struct TVTitle: AppEntity, Codable, Sendable {
    static let typeDisplayRepresentation = TypeDisplayRepresentation(name: "Titolo")
    static let defaultQuery = TVTitleQuery()

    /// "profilo|nome" (profilo vuoto = quello attivo su questo dispositivo).
    var id: String
    var name: String
    var profileID: String?
    var profileName: String?

    init(name: String, profile: UserProfile? = nil) {
        id = "\(profile?.id ?? "")|\(name)"
        self.name = name
        profileID = profile?.id
        profileName = profile?.name
    }

    /// Come si dice a voce: senza "(anno)" finale.
    var spokenName: String {
        name.replacingOccurrences(of: #"\s*\((19|20)\d{2}\)\s*$"#, with: "", options: .regularExpression)
    }

    var displayRepresentation: DisplayRepresentation {
        guard let profileName else { return DisplayRepresentation(title: "\(spokenName)") }
        return DisplayRepresentation(title: "\(spokenName) con \(profileName)")
    }
}

nonisolated struct TVTitleQuery: EntityStringQuery {
    func entities(for identifiers: [String]) async throws -> [TVTitle] {
        let all = await TVTitleStore.titles()
        return identifiers.compactMap { id in all.first { $0.id == id } }
    }

    func suggestedEntities() async throws -> [TVTitle] { await TVTitleStore.titles() }

    /// Quando Siri chiede "cosa?": basta una parte del nome, nell'ordine che capita.
    @MainActor
    func entities(matching string: String) async throws -> [TVTitle] {
        // (`normalized` toglie anche accenti e punteggiatura.)
        let words = string.split(separator: " ").map { SyncKey.normalized(String($0)) }.filter { !$0.isEmpty && $0 != "con" }
        guard !words.isEmpty else { return [] }
        return await TVTitleStore.titles().filter { title in
            let text = SyncKey.normalized(title.spokenName + (title.profileName ?? ""))
            // Senza un profilo nella frase, solo le voci senza profilo.
            if let profile = title.profileName, !words.contains(SyncKey.normalized(profile)) { return false }
            return words.allSatisfy { text.contains($0) }
        }
    }
}

/// I titoli del server per Siri, in cache: la frase si riconosce anche prima
/// di aver riletto il server.
enum TVTitleStore {
    private static let key = "Curfs.siri.titles"

    private static var cached: [TVTitle] {
        UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode([TVTitle].self, from: $0) } ?? []
    }

    static func titles() async -> [TVTitle] {
        if cached.isEmpty { await refresh() }
        return cached
    }

    /// Rilegge titoli e profili; se sono cambiati aggiorna le frasi di Siri.
    static func refresh() async {
        guard let server = ProfileServer(),
              let titles = try? await RemoteContentProviderRegistry.makeProvider().search(query: ""),
              let profiles = try? await server.listProfiles() else { return }
        let names = titles.map(\.name)
        let fresh = names.map { TVTitle(name: $0) }
            + profiles.flatMap { profile in names.map { TVTitle(name: $0, profile: profile) } }
        guard fresh.map(\.id) != cached.map(\.id) || fresh.map(\.profileName) != cached.map(\.profileName),
              let data = try? JSONEncoder().encode(fresh) else { return }
        UserDefaults.standard.set(data, forKey: key)
        CurfsShortcuts.updateAppShortcutParameters()
    }
}

struct PlayOnTVIntent: AppIntent {
    static let title: LocalizedStringResource = "Avvia sulla TV"
    static let description = IntentDescription("Accende la TV e fa partire un titolo del tuo server da dove eri rimasto.")
    static let openAppWhenRun = false
    /// Anche dall'HomePod o con l'iPhone bloccato.
    static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    @Parameter(title: "Titolo", requestValueDialog: "Cosa vuoi guardare?")
    var target: TVTitle

    static var parameterSummary: some ParameterSummary { Summary("Avvia \(\.$target) sulla TV") }

    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let server = ProfileServer() else { throw RemoteProviderError.notConfigured }
        let profileID = target.profileID ?? ProfileSync.shared.active?.id
        try await server.requestTVPlayback(title: target.name, profileID: profileID)
        return .result(dialog: "Avvio \(target.spokenName) sulla TV.")
    }
}

struct CurfsShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: PlayOnTVIntent(),
            phrases: [
                "Avvia \(\.$target) su \(.applicationName)",
                "Guarda \(\.$target) su \(.applicationName)",
                "Metti \(\.$target) su \(.applicationName)",
                "Avvia \(.applicationName) sulla TV",
            ],
            shortTitle: "Avvia sulla TV",
            systemImageName: "tv"
        )
    }
}
