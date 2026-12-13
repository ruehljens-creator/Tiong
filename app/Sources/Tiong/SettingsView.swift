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
                Picker(L("Bereich", "Section"), selection: $model.settingsTab) {
                    Text(L("Einstellungen", "Settings")).tag("einstellungen")
                    Text(L("Handbuch", "Manual")).tag("handbuch")
                    Text(L("Lizenzen", "Licenses")).tag("lizenzen")
                }
                .pickerStyle(.segmented).labelsHidden().controlSize(scale >= 1.3 ? .large : .regular)
                Spacer()
                TButton(L("Fertig", "Done")) { dismiss() }.keyboardShortcut(.cancelAction)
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

    private func document(_ id: String) -> some View {
        Group {
            if let blocks = parsed[id] {
                MarkdownView(blocks: blocks, lazy: id == "lizenztexte")
            } else {
                HStack(spacing: 8) { ProgressView().controlSize(.small); Text(L("Der Text wird geladen …", "Loading text …")).plexFont(.subheadline) }
                    .accessibilityElement(children: .combine)
                    .onAppear { model.loadDoc(id); parse(id) }
            }
        }
        .onChange(of: model.docs[id]) { _ in parse(id) }      // auch nach einem Sprachwechsel: neu geladener Text ersetzt den alten
    }
    private func parse(_ id: String) { if let d = model.docs[id] { parsed[id] = MarkdownBlock.parse(d.markdown) } }

    @ViewBuilder private var settings: some View {
        // Ganz oben und in beiden Sprachen beschriftet: Wer die Oberfläche nicht lesen kann, findet hier zurück.
        Card(title: "Sprache der Oberfläche / Interface language") {
            Picker("Sprache der Oberfläche / Interface language", selection: $model.uiLanguage) {
                ForEach(UISprache.allCases, id: \.self) { Text($0.ownName).tag($0) }
            }
            .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            .accessibilityLabel("Sprache der Oberfläche / Interface language")
        }
        Card(title: L("Darstellung", "Appearance")) {
            if model.appearanceChoices.isEmpty { StateLabel(severity: "info", text: L("Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.", "Settings will load as soon as the Tiong service is running.")) }
            Picker(L("Darstellung", "Appearance"), selection: Binding(get: { model.appearance }, set: { model.setAppearance($0) })) {
                ForEach(model.appearanceChoices) { c in Text(c.name).tag(c.id) }
            }
            .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            if let c = model.appearanceChoices.first(where: { $0.id == model.appearance }) {
                Text(c.description).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            }
            let pct = Int((model.fontScale * 100).rounded())
            HStack(spacing: 10) {
                Text(L("Schriftgröße: \(pct) Prozent", "Font size: \(pct) percent")).plexFont(.body)
                TButton(L("Kleiner", "Smaller")) { model.changeFont(-1) }.disabled(model.fontScale <= 1.0)
                    .help(L("Schrift kleiner (Befehl-Minus)", "Smaller Text (Command-Minus)")).accessibilityLabel(L("Schrift kleiner", "Smaller Text"))
                TButton(L("Größer", "Larger")) { model.changeFont(1) }.disabled(model.fontScale >= 2.0)
                    .help(L("Schrift größer (Befehl-Plus)", "Larger Text (Command-Plus)")).accessibilityLabel(L("Schrift größer", "Larger Text"))
                TButton(L("Normal", "Normal")) { model.changeFont(0) }.disabled(model.fontScale == 1.0)
                    .help(L("Normale Schriftgröße (Befehl-0)", "Normal Text Size (Command-0)")).accessibilityLabel(L("Normale Schriftgröße", "Normal Text Size"))
            }
        }
        handleCard
        expertCard
        speechCard
        mcpCard
        pronunciationCard
    }

    private var expertCard: some View {
        Card(title: L("Expertenmodus", "Expert mode")) {
            Toggle(isOn: $model.expertMode) { Text(L("Reiter „Editor“ zeigen", "Show the “Editor” tab")).plexFont(.body) }
                .toggleStyle(.checkbox)
            Text(L("Der Editor zerlegt eine Stelle in Ebenen (Geräusch, Stimmen, Rest) und bearbeitet sie mit Spektrogramm, Gainline, Rauschminderung und Brummfilter. Er verfremdet nicht.",
                   "The editor splits a section into layers (noise, voices, rest) and edits them with spectrogram, gain line, noise reduction and hum filter. It does not disguise."))
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var handleCard: some View {
        Card(title: L("Überhang (Handles)", "Handle length")) {
            if let h = model.handleSeconds {
                let text = L(String(format: "%.1f", h).replacingOccurrences(of: ".", with: ",") + " Sekunden", String(format: "%.1f", h) + " seconds")
                Stepper(value: Binding(get: { h }, set: { model.saveHandles(($0 * 2).rounded() / 2) }), in: 0...5, step: 0.5) {
                    Text(L("Vor und hinter der Markierung: ", "Before and after the selection: ") + text).plexFont(.body)
                }
                .accessibilityLabel(L("Überhang vor und hinter der Markierung", "Handle length before and after the selection"))
                .accessibilityValue(text)
                Text(L("So viel bearbeitet Tiong vor und hinter der markierten Stelle mit. Eingesetzt wird genau die Markierung; der bearbeitete Überhang liegt unsichtbar im Clip, sodass du die Clipkanten in Pro Tools aufziehen kannst. Beim Merken einer Referenzstimme gilt kein Überhang. Vorgabe: 1 Sekunde.",
                       "Tiong processes this much before and after the selection. Exactly the selection is inserted; the processed handles sit hidden in the clip, so you can extend the clip edges in Pro Tools. No handles apply when remembering a reference voice. Default: 1 second."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            } else {
                Text(L("Wird geladen …", "Loading …")).plexFont(.subheadline).foregroundColor(theme.secondary)
            }
        }
    }

    private var speechCard: some View {
        Card(title: L("Klang der Ersatzstimme (Weg B)", "Sound of the replacement voice (Method B)")) {
            if model.speech != nil {
                Text(L("Gilt für alle neuen Aufträge in Weg B. Probiere kleine Schritte und höre das Ergebnis gegen. Die Mitte ist die empfohlene Einstellung.",
                       "Applies to all new jobs in Method B. Try small steps and listen to the result. The middle is the recommended setting."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                speechSlider(L("Lebendigkeit", "Liveliness"), \.lebendigkeit, low: L("gleichmäßig", "even"), high: L("lebendig", "lively"),
                             hint: L("Mehr Lebendigkeit bringt mehr Sprachmelodie, aber auch eher Ausreißer in der Tonhöhe. Weniger klingt gleichmäßiger, aber eher künstlich.",
                                     "More liveliness adds more intonation, but also more pitch outliers. Less sounds more even, but more artificial."))
                speechSlider(L("Ausdruck", "Expression"), \.ausdruck, low: L("zurückhaltend", "restrained"), high: L("ausdrucksstark", "expressive"),
                             hint: L("Wie stark die Stimme betont. Viel Ausdruck kann übertrieben klingen.", "How strongly the voice emphasizes. A lot of expression can sound exaggerated."))
                TButton(L("Auf die Mitte zurücksetzen", "Reset to middle")) { model.speech = .standard; model.saveSpeech() }
                    .disabled(model.speech == .standard)
            } else {
                StateLabel(severity: "info", text: L("Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.", "Settings will load as soon as the Tiong service is running."))
            }
        }
    }

    private func speechSlider(_ title: String, _ key: WritableKeyPath<SpeechSettings, Double>, low: String, high: String, hint: String) -> some View {
        let value = Binding<Double>(get: { model.speech?[keyPath: key] ?? 0.5 }, set: { model.speech?[keyPath: key] = $0 })
        let percent = Int((value.wrappedValue * 100).rounded())
        return VStack(alignment: .leading, spacing: 4) {
            Text(L("\(title): \(percent) Prozent", "\(title): \(percent) percent")).plexFont(.body)
            HStack(spacing: 8) {
                Text(low).plexFont(.subheadline).foregroundColor(theme.secondary).accessibilityHidden(true)
                Slider(value: value, in: 0...1, step: 0.05) { Text(title) } onEditingChanged: { editing in if !editing { model.saveSpeech() } }
                    .accessibilityValue(L("\(percent) Prozent, ", "\(percent) percent, ") + (value.wrappedValue < 0.45 ? low : value.wrappedValue > 0.55 ? high : L("Mitte", "middle")))
                    .accessibilityHint(hint)
                Text(high).plexFont(.subheadline).foregroundColor(theme.secondary).accessibilityHidden(true)
            }
            Text(hint).plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var mcpCard: some View {
        Card(title: L("Bedienung durch andere Programme (MCP-Server)", "Control by other apps (MCP server)")) {
            if let m = model.mcp {
                StateLabel(severity: m.severity, text: m.stateText)
                Text(L("Damit kann zum Beispiel ein Sprachassistent Tiong bedienen. Normalerweise bleibt das aus.", "This lets a voice assistant, for example, control Tiong. Normally this stays off."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                Toggle(L("MCP-Server eingeschaltet", "MCP server on"), isOn: Binding(get: { m.enabled }, set: { on in
                    if on { ask = Ask(id: "steuerung", dialog: m.warning) } else { model.setMcp(level: nil) }
                })).plexFont(.body)
                Toggle(L("Wortlaut des Transkripts herausgeben (Stufe „Inhalte“)", "Share the transcript wording (“Content” level)"), isOn: Binding(get: { m.level == "inhalte" }, set: { on in
                    if on { ask = Ask(id: "inhalte", dialog: m.contentWarning) } else { model.setMcp(level: "steuerung") }
                })).plexFont(.body).disabled(!m.enabled)
            } else {
                StateLabel(severity: "info", text: L("Die Einstellungen werden geladen, sobald der Tiong-Dienst läuft.", "Settings will load as soon as the Tiong service is running."))
            }
        }
    }

    private var pronunciationCard: some View {
        Card(title: L("Aussprache-Wörterbuch", "Pronunciation dictionary")) {
            Text(L("Für Namen und Fachwörter, die in Weg B falsch gesprochen werden. Links die Schreibung im Text, rechts so, wie es gesprochen werden soll. Die Liste bleibt auf diesem Rechner gespeichert; trage keine Namen ein, die die Quelle verraten.",
                   "For names and technical terms that are mispronounced in Method B. Left: the spelling in the text; right: how it should be spoken. The list stays stored on this computer; do not enter names that could reveal the source."))
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(Array($model.pronunciation.enumerated()), id: \.element.id) { i, $e in
                HStack {
                    TextField(L("Schreibung", "Spelling"), text: $e.from).accessibilityLabel(L("Eintrag \(i + 1), Schreibung im Text", "Entry \(i + 1), spelling in text"))
                    Image(systemName: "arrow.right").accessibilityHidden(true)
                    TextField(L("Aussprache", "Pronunciation"), text: $e.to).accessibilityLabel(L("Eintrag \(i + 1), gesprochen als", "Entry \(i + 1), spoken as"))
                    Button { model.pronunciation.removeAll { $0.id == e.id }; model.savePronunciation() } label: { Image(systemName: "minus.circle") }
                        .buttonStyle(.borderless)
                        .accessibilityLabel(e.from.isEmpty ? L("Leeren Eintrag \(i + 1) entfernen", "Remove empty entry \(i + 1)") : L("Eintrag „\(e.from)“ entfernen", "Remove entry “\(e.from)”"))
                        .help(L("Eintrag entfernen", "Remove entry"))
                }
                .plexFont(.body).textFieldStyle(.roundedBorder).autocorrectionDisabled().onSubmit { model.savePronunciation() }
            }
            HStack {
                TButton(L("Eintrag hinzufügen", "Add entry")) { model.pronunciation.append(.init(from: "", to: "")) }
                TButton(L("Sichern", "Save")) { model.savePronunciation() }
            }
        }
    }
}
