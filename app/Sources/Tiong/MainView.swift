import SwiftUI

struct MainView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                switch model.phase {
                case .starting:
                    HStack(spacing: 10) { ProgressView().controlSize(.small); Text("Tiong startet. Das kann beim ersten Mal eine Minute dauern.").plexFont(.body) }
                        .accessibilityElement(children: .combine)
                case .failed(let msg):
                    Card(title: "Tiong arbeitet gerade nicht") {
                        StateLabel(severity: "fehler", text: msg)
                        TButton("Dienst neu starten") { model.retry() }
                    }
                case .running:
                    source
                    // Über der Auswahl, damit Fortschritt, Transkript und Ergebnis ohne Rollen sichtbar sind.
                    if let job = model.job { JobView(job: job) }
                    if !model.busy { choices }
                }
            }
            .padding(18).frame(maxWidth: .infinity, alignment: .leading)
        }
        // Angeheftet: Netzsperre und MCP-Zustand bleiben sichtbar, auch wenn ein langes Transkript rollt.
        .safeAreaInset(edge: .top, spacing: 0) { header }
        .background(theme.background)
        .foregroundColor(theme.text)
        .sheet(isPresented: $model.showSettings) {
            SettingsView().environment(\.theme, theme).environment(\.fontScale, scale).environmentObject(model)
        }
        .alert("Das hat nicht geklappt", isPresented: Binding(get: { model.alert != nil }, set: { if !$0 { model.alert = nil } })) {
            Button("OK") { model.alert = nil }
        } message: { Text(model.alert ?? "") }
    }

    private var logo: NSImage? { NSImage(named: "logo") ?? Bundle.main.image(forResource: "logo") }
    private var settingsButton: some View {
        Button { model.openSettings() } label: { Label("Einstellungen", systemImage: "gearshape").plexFont(.subheadline) }
            .help("Einstellungen, Handbuch und Lizenzen (Befehl-Komma)")
    }
    @ViewBuilder private var states: some View {
        if let s = model.status {
            StateLabel(severity: s.protools.severity, text: s.protools.stateText)
            StateLabel(severity: s.network.severity, text: s.network.stateText)
            if s.mcp.enabled { StateLabel(severity: s.mcp.severity, text: s.mcp.stateText) }      // dauerhaft sichtbar, solange an
        }
        if model.reconnecting { StateLabel(severity: "warnung", text: "Der Tiong-Dienst antwortet gerade nicht. Tiong versucht es weiter.") }
        // Kurz vor Ablauf steht die Freigabefrist auch hier, damit sie bei einem langen Transkript nicht außer Sicht gerät.
        if let rest = model.job?.approvalRemainingS, rest <= 120 {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                StateLabel(severity: "warnung", text: "Ohne Freigabe wird das Transkript in \(AppModel.duration(rest)) verworfen.")
                TButton("Frist verlängern") { model.extendApproval() }
            }
        }
    }

    private var header: some View {
        VStack(spacing: 0) {
            Group {
                if scale < 1.3 {
                    HStack(alignment: .center, spacing: 16) {
                        if let img = logo {
                            Image(nsImage: img).resizable().frame(width: 96, height: 96).clipShape(RoundedRectangle(cornerRadius: 20)).accessibilityHidden(true)
                        }
                        VStack(alignment: .leading, spacing: 3) {
                            Text("Tiong").plexFont(.title, .bold).accessibilityAddTraits(.isHeader)
                            states
                        }
                        Spacer()
                        settingsButton
                    }
                } else {
                    // Große Schrift: Zustände über die volle Breite, Logo klein – sonst frisst die Kopfzeile das Fenster.
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 10) {
                            if let img = logo {
                                Image(nsImage: img).resizable().frame(width: 40, height: 40).clipShape(RoundedRectangle(cornerRadius: 9)).accessibilityHidden(true)
                            }
                            Text("Tiong").plexFont(.title3, .bold).accessibilityAddTraits(.isHeader)
                            Spacer()
                            settingsButton
                        }
                        states
                    }
                }
            }
            .padding(.horizontal, 18).padding(.vertical, 12)
            Rectangle().fill(theme.border).frame(height: theme.borderWidth)
        }
        .background(theme.background)
    }

    private var source: some View {
        Card(title: "O-Ton in Pro Tools") {
            if let c = model.context {
                let dauer = String(format: "%.1f", c.seconds).replacingOccurrences(of: ".", with: ",")
                VStack(alignment: .leading, spacing: 4) {
                    if let all = c.candidates, all.count > 1 {
                        // Region über mehrere Spuren: Welche den O-Ton trägt, entscheidet Tiong beim Start am Ton.
                        Text("Region über \(all.count) Spuren: " + all.map { "„\($0)“" }.joined(separator: ", ")).plexFont(.body, .medium)
                        Text("Beim Start nimmt Tiong die Spur, auf der in der Region Ton liegt.").plexFont(.subheadline).foregroundColor(theme.secondary)
                    } else {
                        Text("Spur „\(c.trackName)“").plexFont(.body, .medium)
                    }
                    Text("Markiert: \(dauer) Sekunden · \(c.channels == 1 ? "Mono" : "Stereo") · Session „\(c.sessionName)“")
                        .plexFont(.subheadline).foregroundColor(theme.secondary)
                }
                .accessibilityElement(children: .combine)
            } else {
                StateLabel(severity: "info", text: model.contextHint ?? "Markiere in Pro Tools den O-Ton auf einer Spur.")
            }
        }
    }

    /// Eine Zeile der Stimmliste: Name und dahinter das Kästchen „Favorit“.
    private func voiceRow(_ v: Voice) -> some View {
        HStack {
            Text(v.name).plexFont(.body)
            Spacer()
            Toggle("Favorit", isOn: Binding(get: { model.isFavorite(v.id) }, set: { model.setFavorite(v.id, $0) }))
                .toggleStyle(.checkbox).plexFont(.subheadline)
                .help("\(v.name) als Favorit markieren. Favoriten stehen in der Liste oben.")
                .accessibilityLabel("\(v.name) als Favorit")
        }
        .padding(.vertical, 2)
        .tag(v.id)
    }

    private var choices: some View {
        Group {
            Card(title: "Ersatzstimme") {
                if model.voices.isEmpty {
                    StateLabel(severity: "fehler", text: "Es ist keine Ersatzstimme installiert. Bitte installiere Tiong neu oder wende dich an die Technik.")
                } else {
                    // Liste statt Aufklappmenü: Mit Pfeil hoch und runter geht man durch die Stimmen, jede spielt sofort an.
                    List(selection: Binding<String?>(get: { model.voiceID }, set: { if let id = $0 { model.selectVoice(id) } })) {
                        if model.favoriteVoices.isEmpty {
                            ForEach(model.voices) { voiceRow($0) }
                        } else {
                            Section("Favoriten") { ForEach(model.favoriteVoices) { voiceRow($0) } }
                            if !model.otherVoices.isEmpty { Section("Weitere Stimmen") { ForEach(model.otherVoices) { voiceRow($0) } } }
                        }
                    }
                    .listStyle(.bordered(alternatesRowBackgrounds: true))
                    .frame(height: 230 * scale)
                    .accessibilityLabel("Ersatzstimme")
                    .accessibilityHint("Mit Pfeil hoch und runter wählst du eine Stimme. Ist „Beim Wechseln vorhören“ eingeschaltet, spielt jede Stimme sofort an.")
                    HStack(spacing: 12) {
                        let playing = model.previewing || model.previewLoading
                        Button { model.togglePreview() } label: {
                            Label(playing ? "Anhalten" : "Vorhören", systemImage: playing ? "stop.fill" : "play.fill").plexFont(.subheadline)
                        }
                        .disabled(!model.voiceKnown)
                        .help(playing ? "Hörprobe anhalten (Befehl-P)" : "Hörprobe dieser Stimme abspielen (Befehl-P)")
                        .accessibilityHint("Spielt eine kurze Hörprobe der gewählten Ersatzstimme über die Tonausgabe dieses Rechners.")
                        Toggle("Beim Wechseln vorhören", isOn: $model.autoPreview)
                            .toggleStyle(.checkbox).plexFont(.subheadline)
                            .help("Jede Stimme spielt an, sobald du sie in der Liste auswählst, auch mit Pfeil hoch und runter.")
                        if model.previewLoading { ProgressView().controlSize(.small).accessibilityLabel("Hörprobe wird geladen") }
                    }
                    if let v = model.voices.first(where: { $0.id == model.voiceID }) {
                        if !v.description.isEmpty {
                            Text(v.description).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                        }
                    } else {
                        StateLabel(severity: "warnung", text: "Die zuletzt gewählte Stimme ist nicht mehr installiert. Bitte wähle eine Stimme aus.")
                    }
                }
            }
            Card(title: "Weg") {
                Picker("Weg der Verfremdung", selection: $model.mode) {
                    Text("A · Stimme umwandeln").tag("a")
                    Text("B · Transkript neu sprechen").tag("b")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
                if let m = model.modes { ProtectionView(info: model.mode == "a" ? m.a : m.b) }
            }
            Card(title: "Ergebnis einsetzen") {
                Picker("Wohin das Ergebnis eingesetzt wird", selection: $model.placement) {
                    Text("Auf neuer Spur direkt unter dem O-Ton").tag("new_track")
                    Text("Auf der Spur des O-Tons, das Original wird überdeckt").tag("replace")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            }
            HStack(spacing: 12) {
                Button("Verfremden") { model.startJob() }
                    .buttonStyle(PrimaryButton()).disabled(!model.canStart).help("Verfremden (Befehl-Eingabe)")
                if model.context == nil {
                    // Den tatsächlichen Grund nennen (z. B. „9 Spuren markiert“), nicht pauschal „fehlt“.
                    Text(model.contextHint.map { "Zum Starten: " + $0 } ?? "Zum Starten fehlt ein markierter O-Ton.")
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                } else if !model.voiceKnown {
                    Text("Zum Starten fehlt eine Ersatzstimme.").plexFont(.subheadline).foregroundColor(theme.secondary)
                }
            }
        }
    }
}

/// Sagt ehrlich, was der gewählte Weg schützt und was nicht.
struct ProtectionView: View {
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    var info: ModeInfo
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if let t = info.timing { Text("Länge: \(t).").plexFont(.subheadline).foregroundColor(theme.secondary) }
            row("Schützt", "checkmark.shield.fill", theme.ok, info.schuetzt)
            row("Schützt nicht", "exclamationmark.shield.fill", theme.warning, info.schuetztNicht)
        }
    }
    private func row(_ title: String, _ symbol: String, _ color: Color, _ items: [String]) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: symbol).foregroundColor(color).accessibilityHidden(true)
            Text("\(title): ").font(.plex(.subheadline, .semibold, scale: scale)) + Text(items.joined(separator: ", ") + ".").font(.plex(.subheadline, scale: scale))
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
    }
}
