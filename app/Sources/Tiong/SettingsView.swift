import SwiftUI

/// Einstellungen, Handbuch und Lizenzen in einem Fenster.
struct SettingsView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    @Environment(\.dismiss) var dismiss
    @State private var ask: Ask?
    @State private var parsed: [String: [MarkdownBlock]] = [:]
    struct Ask: Identifiable { var id: String; var dialog: Dialog }        // id ist die Stufe, die bestätigt wird

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Picker("Bereich", selection: $model.settingsTab) {
                    Text("Einstellungen").tag("einstellungen")
                    Text("Handbuch").tag("handbuch")
                    Text("Lizenzen").tag("lizenzen")
                }
                .pickerStyle(.segmented).labelsHidden().controlSize(scale >= 1.3 ? .large : .regular)
                Spacer()
                TButton("Fertig") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 18).padding(.vertical, 12)
            Rectangle().fill(theme.border).frame(height: theme.borderWidth)
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    switch model.settingsTab {
                    case "handbuch": document("handbuch")
                    case "lizenzen": document("lizenzen"); document("lizenztexte")
                    default: settings
                    }
                }
                .padding(18).frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .frame(minWidth: 480, idealWidth: 640, minHeight: 480, idealHeight: 640)
        .background(theme.background).foregroundColor(theme.text)
        // Vorauswahl ist immer „aus lassen“: Wer nur die Eingabetaste drückt, schaltet nichts ein.
        .alert(ask?.dialog.title ?? "", isPresented: Binding(get: { ask != nil }, set: { if !$0 { ask = nil } }), presenting: ask) { a in
            Button(a.dialog.cancelLabel, role: .cancel) {}.keyboardShortcut(.defaultAction)
            Button(a.dialog.confirmLabel, role: .destructive) { model.setMcp(level: a.id) }
        } message: { a in Text(a.dialog.text) }
    }

    @ViewBuilder private func document(_ id: String) -> some View {
        if let blocks = parsed[id] {
            MarkdownView(blocks: blocks, lazy: id == "lizenztexte")
        } else {
            HStack(spacing: 8) { ProgressView().controlSize(.small); Text("Der Text wird geladen …").plexFont(.subheadline) }
                .accessibilityElement(children: .combine)
                .onAppear { model.loadDoc(id); parse(id) }
                .onChange(of: model.docs[id]) { _ in parse(id) }
        }
    }
    private func parse(_ id: String) { if let d = model.docs[id] { parsed[id] = MarkdownBlock.parse(d.markdown) } }

    @ViewBuilder private var settings: some View {
        Card(title: "Darstellung") {
            if model.appearanceChoices.isEmpty { StateLabel(severity: "info", text: "Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.") }
            Picker("Darstellung", selection: Binding(get: { model.appearance }, set: { model.setAppearance($0) })) {
                ForEach(model.appearanceChoices) { c in Text(c.name).tag(c.id) }
            }
            .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            if let c = model.appearanceChoices.first(where: { $0.id == model.appearance }) {
                Text(c.description).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 10) {
                Text("Schriftgröße: \(Int((model.fontScale * 100).rounded())) Prozent").plexFont(.body)
                TButton("Kleiner") { model.changeFont(-1) }.disabled(model.fontScale <= 1.0).help("Schrift kleiner (Befehl-Minus)").accessibilityLabel("Schrift kleiner")
                TButton("Größer") { model.changeFont(1) }.disabled(model.fontScale >= 2.0).help("Schrift größer (Befehl-Plus)").accessibilityLabel("Schrift größer")
                TButton("Normal") { model.changeFont(0) }.disabled(model.fontScale == 1.0).help("Normale Schriftgröße (Befehl-0)").accessibilityLabel("Normale Schriftgröße")
            }
        }
        speechCard
        mcpCard
        pronunciationCard
    }

    private var speechCard: some View {
        Card(title: "Klang der Ersatzstimme (Weg B)") {
            if model.speech != nil {
                Text("Gilt für alle neuen Aufträge in Weg B. Probiere kleine Schritte und höre das Ergebnis gegen. Die Mitte ist die empfohlene Einstellung.")
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                speechSlider("Lebendigkeit", \.lebendigkeit, low: "gleichmäßig", high: "lebendig",
                             hint: "Mehr Lebendigkeit bringt mehr Sprachmelodie, aber auch eher Ausreißer in der Tonhöhe. Weniger klingt gleichmäßiger, aber eher künstlich.")
                speechSlider("Ausdruck", \.ausdruck, low: "zurückhaltend", high: "ausdrucksstark",
                             hint: "Wie stark die Stimme betont. Viel Ausdruck kann übertrieben klingen.")
                TButton("Auf die Mitte zurücksetzen") { model.speech = .standard; model.saveSpeech() }
                    .disabled(model.speech == .standard)
            } else {
                StateLabel(severity: "info", text: "Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.")
            }
        }
    }

    private func speechSlider(_ title: String, _ key: WritableKeyPath<SpeechSettings, Double>, low: String, high: String, hint: String) -> some View {
        let value = Binding<Double>(get: { model.speech?[keyPath: key] ?? 0.5 }, set: { model.speech?[keyPath: key] = $0 })
        let percent = Int((value.wrappedValue * 100).rounded())
        return VStack(alignment: .leading, spacing: 4) {
            Text("\(title): \(percent) Prozent").plexFont(.body)
            HStack(spacing: 8) {
                Text(low).plexFont(.subheadline).foregroundColor(theme.secondary).accessibilityHidden(true)
                Slider(value: value, in: 0...1, step: 0.05) { Text(title) } onEditingChanged: { editing in if !editing { model.saveSpeech() } }
                    .accessibilityValue("\(percent) Prozent, \(value.wrappedValue < 0.45 ? low : value.wrappedValue > 0.55 ? high : "Mitte")")
                    .accessibilityHint(hint)
                Text(high).plexFont(.subheadline).foregroundColor(theme.secondary).accessibilityHidden(true)
            }
            Text(hint).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var mcpCard: some View {
        Card(title: "Bedienung durch andere Programme (MCP-Server)") {
            if let m = model.mcp {
                StateLabel(severity: m.severity, text: m.stateText)
                Text("Damit kann zum Beispiel ein Sprachassistent Tiong bedienen. Normalerweise bleibt das aus.")
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                Toggle("MCP-Server eingeschaltet", isOn: Binding(get: { m.enabled }, set: { on in
                    if on { ask = Ask(id: "steuerung", dialog: m.warning) } else { model.setMcp(level: nil) }
                })).plexFont(.body)
                Toggle("Wortlaut des Transkripts herausgeben (Stufe „Inhalte“)", isOn: Binding(get: { m.level == "inhalte" }, set: { on in
                    if on { ask = Ask(id: "inhalte", dialog: m.contentWarning) } else { model.setMcp(level: "steuerung") }
                })).plexFont(.body).disabled(!m.enabled)
            } else {
                StateLabel(severity: "info", text: "Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.")
            }
        }
    }

    private var pronunciationCard: some View {
        Card(title: "Aussprache-Wörterbuch") {
            Text("Für Namen und Fachwörter, die in Weg B falsch gesprochen werden. Links die Schreibung im Text, rechts so, wie es gesprochen werden soll. Die Liste bleibt auf diesem Rechner gespeichert; trage keine Namen ein, die die Quelle verraten.")
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(Array($model.pronunciation.enumerated()), id: \.element.id) { i, $e in
                HStack {
                    TextField("Schreibung", text: $e.from).accessibilityLabel("Eintrag \(i + 1), Schreibung im Text")
                    Image(systemName: "arrow.right").accessibilityHidden(true)
                    TextField("Aussprache", text: $e.to).accessibilityLabel("Eintrag \(i + 1), gesprochen als")
                    Button { model.pronunciation.removeAll { $0.id == e.id }; model.savePronunciation() } label: { Image(systemName: "minus.circle") }
                        .buttonStyle(.borderless)
                        .accessibilityLabel(e.from.isEmpty ? "Leeren Eintrag \(i + 1) entfernen" : "Eintrag „\(e.from)“ entfernen")
                        .help("Eintrag entfernen")
                }
                .plexFont(.body).textFieldStyle(.roundedBorder).autocorrectionDisabled().onSubmit { model.savePronunciation() }
            }
            HStack {
                TButton("Eintrag hinzufügen") { model.pronunciation.append(.init(from: "", to: "")) }
                TButton("Sichern") { model.savePronunciation() }
            }
        }
    }
}
