//
//  SeriesExtras.swift
//  Curfs
//
//  Punto d'aggancio facoltativo della scheda serie: episodi che non ci sono
//  né in libreria né sul server ma che si possono procurare in altro modo
//  (un'estensione li fornisce con la pagina da aprire per ognuno). La scheda
//  li mostra nelle loro stagioni, anche quelle che mancano del tutto, così
//  si passa alla stagione e si sceglie lì. Nessuna estensione nella versione
//  pubblica: la scheda è quella di sempre.
//

import SwiftUI

struct ExtraEpisode: Identifiable, Hashable, Sendable {
    var season: Int
    var number: Int
    var title: String
    var released: String
    var id: String { "\(season)|\(number)" }
}

@MainActor
protocol SeriesExtrasProvider: AnyObject {
    /// Tutti gli episodi già usciti della serie (si scartano poi quelli che ci sono).
    func episodes(forShow names: [String]) async -> [ExtraEpisode]
    /// Pagina che si apre toccando un episodio che manca.
    func destination(for episode: ExtraEpisode, show names: [String]) -> AnyView
    /// Pagina per una stagione che manca tutta (nil = niente tasto).
    func seasonDestination(_ season: Int, show names: [String]) -> AnyView?
    /// Riga di stato sotto il titolo (es. download in corso), se c'è.
    func status(for episode: ExtraEpisode, show names: [String]) -> String?
}

@MainActor
enum SeriesExtras {
    static var provider: SeriesExtrasProvider?
}
