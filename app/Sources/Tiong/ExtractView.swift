import SwiftUI

/// Die beiden Funktionen von Tiong als Reiter: Verfremden (Grundfunktion) und Stimme freistellen (eigene, neue Funktion).
/// Zwei große Reiter mit Symbol und Text statt eines unscheinbaren Umschalters – man soll sofort sehen, wo man ist.
struct FunctionTabs: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme

    var body: some View {
        HStack(spacing: 8) {
            tab("verfremden", L("Verfremden", "Disguise"), L("Quelle schützen", "Protect a source"), "theatermasks.fill")
            tab("freistellen", L("Stimme freistellen", "Isolate a voice"), L("Neu · verfremdet nicht", "New · does not disguise"), "person.wave.2.fill")
            if model.expertMode || model.job?.function == "editor" {
                tab("editor", L("Editor", "Editor"), L("Experten · verfremdet nicht", "Expert · does not disguise"), "waveform.and.magnifyingglass")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(L("Funktion", "Function"))
    }

    private func tab(_ id: String, _ title: String, _ sub: String, _ symbol: String) -> some View {
        let on = model.function == id
        return Button { model.chooseFunction(id) } label: {
            HStack(spacing: 10) {
                Image(systemName: symbol).font(.system(size: 20)).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 1) {
                    Text(title).plexFont(.headline, .semibold)
                    Text(sub).plexFont(.caption)
                }
                Spacer(minLength: 0)
                if on { Image(systemName: "checkmark.circle.fill").accessibilityHidden(true) }      // gewählt: nie nur über Farbe
            }
            .padding(.horizontal, 12).padding(.vertical, 9).frame(maxWidth: .infinity, alignment: .leading)
            .foregroundColor(on ? theme.onAccent : theme.text)
            .background(on ? theme.accent : theme.card)
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(on ? theme.accent : theme.border, lineWidth: max(theme.borderWidth, on ? 2 : 1)))
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(model.busy && !on)
        .help(id == "freistellen" ? L("Stimme freistellen (Befehl-Umschalt-2)", "Isolate a voice (Command-Shift-2)")
              : id == "editor" ? L("Editor (Befehl-Umschalt-3)", "Editor (Command-Shift-3)") : L("Verfremden (Befehl-Umschalt-1)", "Disguise (Command-Shift-1)"))
        .accessibilityLabel(title + ", " + sub)
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
        .accessibilityHint(model.busy && !on ? L("Nicht verfügbar, solange ein Auftrag läuft.", "Not available while a job is running.") : "")
    }
}

/// Reiter „Stimme freistellen“: alles, was vor dem Start einzustellen ist.
struct ExtractChoices: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale

    var body: some View {
        Group {
            Card(title: L("Stimme freistellen", "Isolate a voice")) {
                Text(L("Sprechen in der markierten Stelle mehrere Personen, holt Tiong eine davon in den Vordergrund oder stellt sie ganz frei. Länge und Lage bleiben samplegenau.",
                       "If several people speak in the selection, Tiong brings one of them to the foreground or isolates it completely. Length and position stay sample-accurate."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                StateLabel(severity: "warnung", text: L("Diese Funktion verfremdet nicht. Die Stimme bleibt erkennbar. Zum Schutz einer Quelle nimm den Reiter „Verfremden“.",
                                                        "This function does not disguise. The voice stays recognizable. To protect a source, use the “Disguise” tab."))
                if !model.extractAvailable {
                    StateLabel(severity: "fehler", text: L("Das Freistellen ist in dieser Installation nicht vorhanden. Bitte installiere Tiong neu oder wende dich an die Technik.",
                                                           "Isolating is not available in this installation. Please reinstall Tiong or contact technical support."))
                }
            }
            Card(title: L("Welche Stimme?", "Which voice?")) {
                Picker(L("Wie die Stimme bestimmt wird", "How the voice is determined"), selection: $model.extractSpeaker) {
                    Text(L("Tiong erkennt die Stimmen, ich wähle nach Hörprobe", "Tiong detects the voices, I choose by preview")).tag("auto")
                    Text(L("Die gemerkte Referenzstimme", "The remembered reference voice")).tag("referenz")
                    Text(L("Alle Stimmen: jede kommt einzeln auf eine eigene Spur", "All voices: each one goes on its own track")).tag("alle")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
                if model.extractSpeaker == "alle" {
                    Text(L("Tiong legt für jede erkannte Stimme eine neue Spur direkt unter dem O-Ton an („Stimme 1“, „Stimme 2“ …, die mit der längsten Sprechzeit zuerst). Jede Spur enthält nur diese Stimme, an derselben Stelle und gleich lang. Das Original bleibt unberührt.",
                           "Tiong creates a new track directly below the recording for each detected voice (“Voice 1”, “Voice 2” …, the one speaking longest first). Each track contains only that voice, at the same position and of the same length. The original stays untouched."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                    StateLabel(severity: "info", text: L("Wo mehrere gleichzeitig sprechen, bleiben auf jeder Spur Reste der anderen. Ob die anderen Stimmen leise erhalten bleiben (Vordergrund) oder ganz verschwinden (Isolieren), stellst du unten ein. Verfremden und „Wohin“ gibt es hier nicht: Jede Stimme kommt auf eine neue Spur.",
                                                         "Where several speak at once, remnants of the others stay on each track. Whether the other voices stay faintly audible (foreground) or disappear completely (isolate) is set below. Disguising and “where” do not apply here: each voice goes on a new track."))
                }
                if let r = model.reference, r.present {
                    StateLabel(severity: "ok", text: L("Referenz gemerkt (\(AppModel.duration(r.seconds ?? 0))). Sie wird in \(AppModel.duration(((r.remainingS ?? 0) / 60).rounded(.up) * 60)) verworfen.",
                                                       "Reference remembered (\(AppModel.duration(r.seconds ?? 0))). It will be discarded in \(AppModel.duration(((r.remainingS ?? 0) / 60).rounded(.up) * 60))."))
                } else if model.extractSpeaker == "referenz" {
                    StateLabel(severity: "info", text: L("Noch keine Referenz gemerkt.", "No reference remembered yet."))
                }
                Text(L("Referenz: Markiere in Pro Tools eine Stelle, an der nur die gewünschte Person spricht (mindestens 3 Sekunden, am besten aus derselben Aufnahme), und merke sie. Markiere danach die Stelle, die du bearbeiten willst.",
                       "Reference: in Pro Tools, select a section where only the wanted person speaks (at least 3 seconds, ideally from the same recording) and remember it. Then select the section you want to process."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 12) {
                    TButton(L("Markierte Stelle als Referenz merken", "Remember selection as reference")) { model.rememberReference() }
                        .disabled(!model.canRemember)
                        .help(L("Merkt nur den Stimmabdruck, im Arbeitsspeicher. Die Session wird nicht verändert. (Befehl-R)", "Remembers only the voice print, in memory. The session is not changed. (Command-R)"))
                    if model.reference?.present == true {
                        TButton(L("Referenz verwerfen", "Discard reference")) { model.forgetReference() }.disabled(model.busy)
                    }
                }
            }
            Card(title: model.extractSpeaker == "alle" ? L("Was soll auf jeder Spur herauskommen?", "What should come out on each track?") : L("Was soll herauskommen?", "What should come out?")) {
                Picker(L("Ergebnis", "Result"), selection: $model.extractOutput) {
                    Text(L("Vordergrund: Die Stimme steht über den anderen, der Rest bleibt hörbar", "Foreground: the voice stands above the others, the rest stays audible")).tag("vordergrund")
                    Text(L("Isolieren: nur diese Stimme", "Isolate: only this voice")).tag("isolieren")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
                if model.extractOutput == "vordergrund" && (!model.extractDisguise || model.extractSpeaker == "alle") {
                    let db = Int(model.extractGain.rounded())
                    HStack(spacing: 10) {
                        Text(L("Abstand:", "Distance:")).plexFont(.body)
                        Slider(value: $model.extractGain, in: 3...30, step: 1)
                            .accessibilityLabel(L("Abstand der Stimme zum Rest", "Distance of the voice to the rest"))
                            .accessibilityValue(L("\(db) Dezibel", "\(db) decibels"))
                        Text("\(db) dB").plexFont(.body).monospacedDigit().frame(minWidth: 52 * scale, alignment: .trailing).accessibilityHidden(true)
                    }
                    Text(L("Um so viele Dezibel werden die anderen Stimmen abgesenkt. Je größer der Abstand, desto eher hört man die Grenzen der Trennung. 12 dB sind ein guter Anfang.",
                           "The other voices are lowered by this many decibels. The larger the distance, the more audible the limits of the separation. 12 dB is a good start."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                } else if model.extractOutput == "isolieren" {
                    Text(model.extractSpeaker == "alle"
                         ? L("Isolieren: Auf jeder Spur ist nur diese Stimme, dazwischen Stille. Das klingt abgehackt, wenn man eine Spur allein hört; Pausen und Raumton liegen auf keiner Spur. Der Vordergrund-Modus behält den Rest leise.",
                             "Isolate: each track holds only that voice, with silence in between. That sounds choppy when a track is heard alone; pauses and room tone are on none of the tracks. Foreground mode keeps the rest quietly.")
                         : L("Isolieren zeigt die Grenzen der Trennung am deutlichsten: Wo zwei gleichzeitig sprechen, bleiben Reste. Der Vordergrund-Modus verdeckt sie.",
                             "Isolating shows the limits of the separation most clearly: where two speak at once, remnants stay. Foreground mode covers them."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
            if model.extractSpeaker != "alle" {                     // greift nur beim Freistellen einer einzelnen Stimme
            Card(title: L("Zusätzlich verfremden", "Also disguise")) {
                Toggle(L("Nur die freigestellte Person verfremden (Weg A), der Rest bleibt unverändert", "Disguise only the isolated person (Method A), the rest stays unchanged"), isOn: $model.extractDisguise)
                    .toggleStyle(.checkbox).plexFont(.body)
                if model.extractDisguise {
                    if let v = model.voices.first(where: { $0.id == model.voiceID }) {
                        Text(L("Ersatzstimme: „\(v.name)“. Du wählst sie im Reiter „Verfremden“.", "Replacement voice: “\(v.name)”. You choose it in the “Disguise” tab."))
                            .plexFont(.subheadline).foregroundColor(theme.secondary)
                    } else {
                        StateLabel(severity: "warnung", text: L("Bitte wähle zuerst im Reiter „Verfremden“ eine Ersatzstimme.", "Please choose a replacement voice in the “Disguise” tab first."))
                    }
                    StateLabel(severity: "warnung", text: L("Quellenschutz: Die Trennung gelingt nie vollständig. Im unveränderten Rest kann die Originalstimme leise weiter zu hören sein. Höre die Stelle genau ab, bevor sie gesendet wird.",
                                                            "Source protection: separation is never complete. The original voice may still be faintly audible in the unchanged rest. Listen carefully before the section is broadcast."))
                }
            }
            Card(title: L("Ergebnis einsetzen", "Insert result")) {
                Picker(L("Wohin das Ergebnis eingesetzt wird", "Where the result is inserted"), selection: $model.placement) {
                    Text(L("Auf neuer Spur direkt unter dem O-Ton", "On a new track directly below the recording")).tag("new_track")
                    Text(L("Auf der Spur des O-Tons, das Original wird überdeckt", "On the recording's track, covering the original")).tag("replace")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            }
            }
            HStack(spacing: 12) {
                Button(model.extractSpeaker == "alle" ? L("Stimmen auf Spuren aufteilen", "Split voices onto tracks") : L("Stimme freistellen", "Isolate voice")) { model.startExtract() }
                    .buttonStyle(PrimaryButton()).disabled(!model.canExtract)
                    .help(model.extractSpeaker == "alle" ? L("Stimmen auf Spuren aufteilen (Befehl-Eingabe)", "Split voices onto tracks (Command-Return)") : L("Stimme freistellen (Befehl-Eingabe)", "Isolate voice (Command-Return)"))
                if model.context == nil {
                    Text(model.contextHint.map { L("Zum Starten: ", "To start: ") + $0 } ?? L("Zum Starten fehlt ein markierter O-Ton.", "To start, select a recording."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                } else if model.extractSpeaker == "referenz" && model.reference?.present != true {
                    Text(L("Zum Starten fehlt die Referenzstimme.", "To start, remember a reference voice.")).plexFont(.subheadline).foregroundColor(theme.secondary)
                } else if model.extractSpeaker != "alle" && model.extractDisguise && !model.voiceKnown {
                    Text(L("Zum Starten fehlt eine Ersatzstimme.", "To start, choose a replacement voice.")).plexFont(.subheadline).foregroundColor(theme.secondary)
                }
            }
        }
    }
}

/// Auswahl der Stimme nach Hörprobe. Solange niemand wählt, bleibt die Session unberührt.
struct SpeakerChoiceView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    var job: Job

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(L("Tiong hat \(job.speakers?.count ?? 0) Stimmen gefunden. Höre sie an und wähle die, die du freistellen willst.",
                   "Tiong found \(job.speakers?.count ?? 0) voices. Listen to them and choose the one you want to isolate."))
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(job.speakers ?? []) { sp in
                let playing = model.speakerPlaying == sp.index
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(L("Stimme \(sp.index + 1)", "Voice \(sp.index + 1)")).plexFont(.body, .medium)
                        Text(L("spricht etwa \(AppModel.duration(sp.seconds))", "speaks for about \(AppModel.duration(sp.seconds))")).plexFont(.subheadline).foregroundColor(theme.secondary)
                    }
                    .accessibilityElement(children: .combine)
                    Spacer()
                    Button { model.toggleSpeakerPreview(sp) } label: {
                        Label(playing ? L("Anhalten", "Stop") : L("Anhören", "Listen"), systemImage: playing ? "stop.fill" : "play.fill").plexFont(.subheadline)
                    }
                    .accessibilityLabel(playing ? L("Hörprobe von Stimme \(sp.index + 1) anhalten", "Stop preview of voice \(sp.index + 1)") : L("Stimme \(sp.index + 1) anhören", "Listen to voice \(sp.index + 1)"))
                    TButton(L("Diese nehmen", "Use this one")) { model.chooseSpeaker(sp.index) }
                        .accessibilityLabel(L("Stimme \(sp.index + 1) freistellen", "Isolate voice \(sp.index + 1)"))
                }
                .padding(.vertical, 3)
            }
            if let rest = job.choiceRemainingS {
                StateLabel(severity: rest <= 120 ? "warnung" : "info",
                           text: L("Ohne Auswahl werden die Hörproben in \(AppModel.duration(rest < 120 ? rest : (rest / 60).rounded(.down) * 60)) verworfen.",
                                   "Without a choice, the previews will be discarded in \(AppModel.duration(rest < 120 ? rest : (rest / 60).rounded(.down) * 60))."))
            }
        }
    }
}
