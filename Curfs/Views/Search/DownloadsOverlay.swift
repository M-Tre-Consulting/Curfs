//
//  DownloadsOverlay.swift
//  Curfs
//
//  Download: un tasto rotondo in Liquid Glass in basso a destra, sempre
//  presente sopra a tutte le schede (RootTabView, dal 2026-12-21) (solo la freccia giù) che, toccato, apre un pannello
//  alto quanto i download presenti (su Mac un popover di sistema); la X o un
//  tocco fuori lo richiudono.
//  Prima era un pannello con una riga per download largo tutto lo schermo:
//  scaricando una stagione intera copriva mezza pagina.
//

import SwiftUI

/// Altri download da mostrare nello stesso pannello (es. quelli che fa un
/// server per conto dell'utente). Nessuno nella versione pubblica: il
/// pannello mostra solo i download di questo dispositivo.
@MainActor
protocol DownloadsPanelExtension: AnyObject {
    /// Download in corso altrove: contano per mostrare il tasto e il numerino.
    var activeCount: Int { get }
    /// Righe sotto quelle del dispositivo (vuota se non c'è niente).
    func section() -> AnyView
    /// Aggiornamenti frequenti finché il pannello è aperto.
    func watch() async
}

@MainActor
enum DownloadsPanel {
    static var `extension`: DownloadsPanelExtension?

    /// Il tasto si mostra se c'è qualcosa in corso, qui o altrove.
    static func isVisible(_ manager: RemoteDownloadManager) -> Bool {
        manager.hasActiveDownloads || (`extension`?.activeCount ?? 0) > 0
    }
}

struct DownloadsOverlay: View {
    var manager: RemoteDownloadManager

    @State private var isExpanded = false

    var body: some View {
        #if os(iOS)
        // Pannello nostro, non un popover di sistema: con il tasto in basso a
        // destra il sistema lo apriva sotto, schiacciato sulla barra delle
        // schede, oppure di fianco e tagliato.
        ZStack(alignment: .bottomTrailing) {
            if isExpanded {
                Color.black.opacity(0.001)
                    .ignoresSafeArea()
                    .onTapGesture { isExpanded = false }
                    .accessibilityHidden(true)
            }
            VStack(alignment: .trailing, spacing: 12) {
                if isExpanded {
                    panel
                        .glassEffect(.regular, in: RoundedRectangle(cornerRadius: 26, style: .continuous))
                        .accessibilityAddTraits(.isModal)
                        .accessibilityAction(.escape) { isExpanded = false }
                        .transition(.scale(scale: 0.2, anchor: .bottomTrailing).combined(with: .opacity))
                }
                toggleButton
            }
            .padding(16)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
        .animation(.spring(duration: 0.32, bounce: 0.18), value: isExpanded)
        #else
        toggleButton
            .popover(isPresented: $isExpanded, arrowEdge: .bottom) { panel }
            .padding(.trailing, 16)
            .padding(.bottom, 16)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
        #endif
    }

    private var toggleButton: some View {
        Button {
            isExpanded.toggle()
        } label: {
            Image(systemName: "arrow.down")
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(.primary)
                .frame(width: 50, height: 50)
                .contentShape(Circle())
                .overlay(alignment: .topTrailing) {
                    let count = manager.items.filter { $0.state.isActive }.count + (DownloadsPanel.extension?.activeCount ?? 0)
                    if count > 0 && DownloadsPanel.extension != nil {
                        Text(verbatim: "\(count)")
                            .font(.caption2.bold())
                            .foregroundStyle(.white)
                            .padding(.horizontal, 5).padding(.vertical, 2)
                            .background(Capsule().fill(Color.accentColor))
                            .offset(x: 2, y: -2)
                    }
                }
        }
        .buttonStyle(.plain)
        .glassEffect(.regular.interactive(), in: Circle())
        .accessibilityLabel(Text("Download"))
    }

    /// Alto quanto le righe che contiene; se non ci stanno nello spazio che il
    /// pannello ha sullo schermo, le righe scorrono dentro.
    private var panel: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Download")
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Button {
                    isExpanded = false
                } label: {
                    Image(systemName: "xmark")
                        .font(.system(size: 12, weight: .bold))
                        .foregroundStyle(.secondary)
                        .frame(width: 26, height: 26)
                        .background(.white.opacity(0.1), in: Circle())
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text("Chiudi"))
            }

            ViewThatFits(in: .vertical) {
                rows
                ScrollView { rows }
                    .scrollIndicators(.hidden)
            }
        }
        .padding(14)
        // Larghezza preferita, non fissa: se il popover ha meno spazio il
        // contenuto si stringe invece di uscire dal bordo.
        .frame(idealWidth: DownloadsPanel.extension == nil ? 300 : 340,
               maxWidth: DownloadsPanel.extension == nil ? 300 : 340)
        .task { await DownloadsPanel.extension?.watch() }
    }

    private var rows: some View {
        VStack(alignment: .leading, spacing: 10) {
            if manager.items.isEmpty {
                Text("Nessun download su questo dispositivo.")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            ForEach(manager.items) { item in
                row(for: item)
            }
            if let ext = DownloadsPanel.extension {
                ext.section()
            }
        }
        .animation(.easeInOut(duration: 0.25), value: manager.items.map(\.id))
    }

    @ViewBuilder
    private func row(for item: RemoteDownloadItem) -> some View {
        HStack(spacing: 10) {
            icon(for: item.state)
                .frame(width: 20)

            VStack(alignment: .leading, spacing: 3) {
                Text(item.label)
                    .font(.caption.weight(.medium))
                    .lineLimit(1)
                Text(statusText(for: item.state))
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            Spacer()

            switch item.state {
            case .downloading:
                iconButton("xmark.circle.fill") { manager.cancel(id: item.id) }
            case .paused:
                iconButton("arrow.clockwise.circle.fill", tint: Color.accentColor) { manager.retry(id: item.id) }
                iconButton("xmark.circle.fill") { manager.cancel(id: item.id) }
            case .failed:
                iconButton("arrow.clockwise.circle.fill", tint: Color.accentColor) { manager.retry(id: item.id) }
                iconButton("xmark.circle.fill") { manager.dismiss(id: item.id) }
            case .completed:
                iconButton("xmark.circle.fill") { manager.dismiss(id: item.id) }
            case .finalizing:
                EmptyView()
            }
        }
    }

    private func iconButton(_ systemName: String, tint: Color = .secondary, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: systemName)
                .foregroundStyle(tint)
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder
    private func icon(for state: RemoteDownloadState) -> some View {
        switch state {
        case .downloading(let progress):
            ProgressView(value: progress)
                .progressViewStyle(.circular)
                .tint(Color.accentColor)
        case .paused(let progress):
            ProgressView(value: progress)
                .progressViewStyle(.circular)
                .tint(.secondary)
        case .finalizing:
            ProgressView()
                .progressViewStyle(.circular)
                .tint(Color.accentColor)
        case .completed:
            Image(systemName: "checkmark.circle.fill")
                .foregroundStyle(.white, Color.accentColor)
        case .failed:
            Image(systemName: "exclamationmark.circle.fill")
                .foregroundStyle(.white, .red)
        }
    }

    private func statusText(for state: RemoteDownloadState) -> String {
        switch state {
        case .downloading(let progress):
            return "\(Int(progress * 100))%"
        case .paused(let progress):
            return String(localized: "In pausa • \(Int(progress * 100))% — riprendo da qui")
        case .finalizing:
            return String(localized: "Sto completando…")
        case .completed:
            return String(localized: "Completato")
        case .failed(let message):
            return message
        }
    }
}
