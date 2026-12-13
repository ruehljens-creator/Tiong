import SwiftUI

struct MainView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    @Environment(\.openWindow) var openWindow

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                switch model.phase {
                case .starting:
                    HStack(spacing: 10) { ProgressView().controlSize(.small); Text(L("Tiong startet. Das kann beim ersten Mal eine Minute dauern.", "Tiong is starting. The first start can take a minute.")).plexFont(.body) }
                        .accessibilityElement(children: .combine)
                case .failed(let msg):
                    Card(title: L("Tiong arbeitet gerade nicht", "Tiong is not working right now")) {
                        StateLabel(severity: "fehler", text: msg)
                        TButton(L("Dienst neu starten", "Restart service")) { model.retry() }
                    }
                case .running:
                    // Zwei Funktionen, zwei Reiter: Das Freistellen ist etwas anderes als das Verfremden und steht deshalb für sich.
                    FunctionTabs()
                    source
                    // Über der Auswahl, damit Fortschritt, Transkript und Ergebnis ohne Rollen sichtbar sind.
                    // Ein Ergebnis steht nur im Reiter seiner Funktion.
                    if let job = model.job, job.function == model.function { JobView(job: job) }
                    if model.function == "editor" { EditorStart() }
                    else if !model.busy { if model.function == "freistellen" { ExtractChoices() } else { choices } }
                }
            }
            .padding(18).frame(maxWidth: .infinity, alignment: .leading)
        }
        // Angeheftet: Netzsperre und MCP-Zustand bleiben sichtbar, auch wenn ein langes Transkript rollt.
        .safeAreaInset(edge: .top, spacing: 0) { header }
        .background(theme.background)
        .foregroundColor(theme.text)
        .onChange(of: model.editorWindowRequest) { _ in openWindow(id: "editor") }     // Ebenen fertig: Editor-Fenster auf
        .sheet(isPresented: $model.showSettings) {
            SettingsView().environment(\.theme, theme).environment(\.fontScale, scale).environmentObject(model)
        }
        .alert(L("Das hat nicht geklappt", "That did not work"), isPresented: Binding(get: { model.alert != nil }, set: { if !$0 { model.alert = nil } })) {
            Button("OK") { model.alert = nil }
        } message: { Text(model.alert ?? "") }
    }

    private var logo: NSImage? { NSImage(named: "logo") ?? Bundle.main.image(forResource: "logo") }
    private var settingsButton: some View {
        Button { model.openSettings() } label: { Label(L("Einstellungen", "Settings"), systemImage: "gearshape").plexFont(.subheadline) }
            .help(L("Einstellungen, Handbuch und Lizenzen (Befehl-Komma)", "Settings, manual and licenses (Command-Comma)"))
    }
    @ViewBuilder private var states: some View {
        if let s = model.status {
            StateLabel(severity: s.protools.severity, text: s.protools.stateText)
            StateLabel(severity: s.network.severity, text: s.network.stateText)
            if s.mcp.enabled { StateLabel(severity: s.mcp.severity, text: s.mcp.stateText) }      // dauerhaft sichtbar, solange an
        }
        if model.reconnecting { StateLabel(severity: "warnung", text: L("Der Tiong-Dienst antwortet gerade nicht. Tiong versucht es weiter.", "The Tiong service is not responding right now. Tiong keeps trying.")) }
        // Kurz vor Ablauf steht die Freigabefrist auch hier, damit sie bei einem langen Transkript nicht außer Sicht gerät.
        if let rest = model.job?.approvalRemainingS, rest <= 120 {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                StateLabel(severity: "warnung", text: L("Ohne Freigabe wird das Transkript in \(AppModel.duration(rest)) verworfen.",
                                                        "Without approval, the transcript will be discarded in \(AppModel.duration(rest))."))
                TButton(L("Frist verlängern", "Extend time limit")) { model.extendApproval() }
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
        Card(title: L("O-Ton in Pro Tools", "Recording in Pro Tools")) {
            if let c = model.context {
                let dauerEN = String(format: "%.1f", c.seconds)
                let dauer = dauerEN.replacingOccurrences(of: ".", with: ",")
                VStack(alignment: .leading, spacing: 4) {
                    if let all = c.candidates, all.count > 1 {
                        // Region über mehrere Spuren: Welche den O-Ton trägt, entscheidet Tiong beim Start am Ton.
                        Text(L("Region über \(all.count) Spuren: ", "Clip across \(all.count) tracks: ") + all.map { L("„\($0)“", "“\($0)”") }.joined(separator: ", ")).plexFont(.body, .medium)
                        Text(L("Beim Start nimmt Tiong die Spur, auf der in der Region Ton liegt.", "On start, Tiong uses the track that has audio within the clip.")).plexFont(.subheadline).foregroundColor(theme.secondary)
                    } else {
                        Text(L("Spur „\(c.trackName)“", "Track “\(c.trackName)”")).plexFont(.body, .medium)
                    }
                    Text(L("Markiert: \(dauer) Sekunden · \(c.channels == 1 ? "Mono" : "Stereo") · Session „\(c.sessionName)“",
                           "Selected: \(dauerEN) seconds · \(c.channels == 1 ? "mono" : "stereo") · session “\(c.sessionName)”"))
                        .plexFont(.subheadline).foregroundColor(theme.secondary)
                }
                .accessibilityElement(children: .combine)
            } else {
                StateLabel(severity: "info", text: model.contextHint ?? L("Markiere in Pro Tools den O-Ton auf einer Spur.", "Select the recording on a track in Pro Tools."))
            }
        }
    }

    /// Eine Zeile der Stimmliste: Name und dahinter das Kästchen „Favorit“.
    private func voiceRow(_ v: Voice) -> some View {
        HStack {
            Text(v.name).plexFont(.body)
            Spacer()
            Toggle(L("Favorit", "Favorite"), isOn: Binding(get: { model.isFavorite(v.id) }, set: { model.setFavorite(v.id, $0) }))
                .toggleStyle(.checkbox).plexFont(.subheadline)
                .help(L("\(v.name) als Favorit markieren. Favoriten stehen in der Liste oben.", "Mark \(v.name) as a favorite. Favorites appear at the top of the list."))
                .accessibilityLabel(L("\(v.name) als Favorit", "\(v.name) as favorite"))
        }
        .padding(.vertical, 2)
        .tag(v.id)
    }

    private var choices: some View {
        Group {
            Card(title: L("Ersatzstimme", "Replacement voice")) {
                if model.voices.isEmpty {
                    StateLabel(severity: "fehler", text: L("Es ist keine Ersatzstimme installiert. Bitte installiere Tiong neu oder wende dich an die Technik.", "No replacement voice is installed. Please reinstall Tiong or contact technical support."))
                } else {
                    // Liste statt Aufklappmenü: Mit Pfeil hoch und runter geht man durch die Stimmen, jede spielt sofort an.
                    List(selection: Binding<String?>(get: { model.voiceID }, set: { if let id = $0 { model.selectVoice(id) } })) {
                        if model.favoriteVoices.isEmpty {
                            ForEach(model.voices) { voiceRow($0) }
                        } else {
                            Section(L("Favoriten", "Favorites")) { ForEach(model.favoriteVoices) { voiceRow($0) } }
                            if !model.otherVoices.isEmpty { Section(L("Weitere Stimmen", "More voices")) { ForEach(model.otherVoices) { voiceRow($0) } } }
                        }
                    }
                    .listStyle(.bordered(alternatesRowBackgrounds: true))
                    .frame(height: 230 * scale)
                    .accessibilityLabel(L("Ersatzstimme", "Replacement voice"))
                    .accessibilityHint(L("Mit Pfeil hoch und runter wählst du eine Stimme. Ist „Beim Wechseln vorhören“ eingeschaltet, spielt jede Stimme sofort an.",
                                         "Use the Up and Down arrow keys to choose a voice. If “Preview when switching” is on, each voice plays immediately."))
                    HStack(spacing: 12) {
                        let playing = model.previewing || model.previewLoading
                        Button { model.togglePreview() } label: {
                            Label(playing ? L("Anhalten", "Stop") : L("Vorhören", "Preview"), systemImage: playing ? "stop.fill" : "play.fill").plexFont(.subheadline)
                        }
                        .disabled(!model.voiceKnown)
                        .help(playing ? L("Hörprobe anhalten (Befehl-P)", "Stop preview (Command-P)") : L("Hörprobe dieser Stimme abspielen (Befehl-P)", "Play a preview of this voice (Command-P)"))
                        .accessibilityHint(L("Spielt eine kurze Hörprobe der gewählten Ersatzstimme über die Tonausgabe dieses Rechners.",
                                             "Plays a short preview of the selected replacement voice through this computer's audio output."))
                        Toggle(L("Beim Wechseln vorhören", "Preview when switching"), isOn: $model.autoPreview)
                            .toggleStyle(.checkbox).plexFont(.subheadline)
                            .help(L("Jede Stimme spielt an, sobald du sie in der Liste auswählst, auch mit Pfeil hoch und runter.", "Each voice plays as soon as you select it in the list, also with the Up and Down arrow keys."))
                        if model.previewLoading { ProgressView().controlSize(.small).accessibilityLabel(L("Hörprobe wird geladen", "Loading preview")) }
                    }
                    if let v = model.voices.first(where: { $0.id == model.voiceID }) {
                        if !v.description.isEmpty {
                            Text(v.description).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                        }
                    } else {
                        StateLabel(severity: "warnung", text: L("Die zuletzt gewählte Stimme ist nicht mehr installiert. Bitte wähle eine Stimme aus.", "The last selected voice is no longer installed. Please choose a voice."))
                    }
                }
            }
            Card(title: L("Weg", "Method")) {
                Picker(L("Weg der Verfremdung", "Disguise method"), selection: $model.mode) {
                    Text(L("A · Stimme umwandeln", "A · Convert voice")).tag("a")
                    Text(L("B · Transkript neu sprechen", "B · Re-speak transcript")).tag("b")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
                if let m = model.modes { ProtectionView(info: model.mode == "a" ? m.a : m.b) }
                // Je Auftrag: steuert Spracherkennung und Aussprache in Weg B. Gespeichert wie die Länge der neuen Fassung.
                Picker(L("Sprache im O-Ton:", "Language of the recording:"), selection: $model.speechLanguage) {
                    Text(L("Deutsch", "German")).tag("de")
                    Text(L("Englisch", "English")).tag("en")
                }
                .pickerStyle(.radioGroup).plexFont(.body)
                .accessibilityLabel(L("Sprache im O-Ton", "Language of the recording"))
                .accessibilityHint(L("Bestimmt Spracherkennung und Aussprache in Weg B. Weg A ist sprachunabhängig.",
                                     "Determines speech recognition and pronunciation in Method B. Method A works with any language."))
            }
            Card(title: L("Ergebnis einsetzen", "Insert result")) {
                Picker(L("Wohin das Ergebnis eingesetzt wird", "Where the result is inserted"), selection: $model.placement) {
                    Text(L("Auf neuer Spur direkt unter dem O-Ton", "On a new track directly below the recording")).tag("new_track")
                    Text(L("Auf der Spur des O-Tons, das Original wird überdeckt", "On the recording's track, covering the original")).tag("replace")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            }
            HStack(spacing: 12) {
                Button(L("Verfremden", "Disguise")) { model.startJob() }
                    .buttonStyle(PrimaryButton()).disabled(!model.canStart).help(L("Verfremden (Befehl-Eingabe)", "Disguise (Command-Return)"))
                if model.context == nil {
                    // Den tatsächlichen Grund nennen (z. B. „9 Spuren markiert“), nicht pauschal „fehlt“.
                    Text(model.contextHint.map { L("Zum Starten: ", "To start: ") + $0 } ?? L("Zum Starten fehlt ein markierter O-Ton.", "To start, select a recording."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                } else if !model.voiceKnown {
                    Text(L("Zum Starten fehlt eine Ersatzstimme.", "To start, choose a replacement voice.")).plexFont(.subheadline).foregroundColor(theme.secondary)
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
            if let t = info.timing { Text(L("Länge: \(t).", "Length: \(t).")).plexFont(.subheadline).foregroundColor(theme.secondary) }
            row(L("Schützt", "Protects"), "checkmark.shield.fill", theme.ok, info.schuetzt)
            row(L("Schützt nicht", "Does not protect"), "exclamationmark.shield.fill", theme.warning, info.schuetztNicht)
        }
    }
    private func row(_ title: String, _ symbol: String, _ color: Color, _ items: [String]) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: symbol).foregroundColor(color).accessibilityHidden(true)
            Text(title + ": ").font(.plex(.subheadline, .semibold, scale: scale)) + Text(items.joined(separator: ", ") + ".").font(.plex(.subheadline, scale: scale))
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
    }
}
