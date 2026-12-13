import SwiftUI

struct JobView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    var job: Job

    /// Was gerade läuft – auch während die Auswahl ausgeblendet ist.
    private var heading: String {
        if job.mode == "r" { return L("Stimme freistellen · Referenz merken", "Isolate a voice · remember reference") }
        if job.mode == "e" { return L("Editor · Geräusch und Stimmen als Ebenen bearbeiten", "Editor · edit noise and voices as layers") }
        if job.mode == "f" && job.extract?.speaker == "alle" {
            let how = job.extract?.output == "isolieren" ? L("isoliert", "isolated") : L("Vordergrund, \(Int(job.extract?.gainDb ?? 12)) dB Abstand", "foreground, \(Int(job.extract?.gainDb ?? 12)) dB distance")
            return L("Stimme freistellen · alle Stimmen auf eigene Spuren, ", "Isolate a voice · all voices on separate tracks, ") + how
        }
        if job.mode == "f" {
            let what = job.extract?.output == "isolieren" ? L("Isolieren", "Isolate") : (job.voice != nil ? L("Vordergrund", "Foreground") : L("Vordergrund, \(Int(job.extract?.gainDb ?? 12)) dB Abstand", "Foreground, \(Int(job.extract?.gainDb ?? 12)) dB distance"))
            let also = job.voice.map { L(" · zusätzlich verfremdet mit „\($0.name)“", " · also disguised with “\($0.name)”") } ?? ""
            return L("Stimme freistellen · ", "Isolate a voice · ") + what + also
        }
        return L("Weg \(job.mode.uppercased()) · Ersatzstimme „\(job.voice?.name ?? "")“", "Method \(job.mode.uppercased()) · replacement voice “\(job.voice?.name ?? "")”")
    }

    var body: some View {
        Card(title: job.active ? L("Verarbeitung", "Processing") : L("Ergebnis", "Result")) {
            // Welcher Weg und welche Stimme gelten – auch während die Auswahl ausgeblendet ist.
            Text(heading).plexFont(.subheadline).foregroundColor(theme.secondary)
            if job.active {
                if let step = job.step {
                    Text(L("Schritt \(step) von \(job.steps): \(job.stateText)", "Step \(step) of \(job.steps): \(job.stateText)")).plexFont(.body, .medium)
                }
                if !job.needsApproval && job.needsSpeaker != true {
                    ProgressView(value: job.progress).tint(theme.accent)
                        .accessibilityLabel(job.stateText).accessibilityValue(L("\(Int(job.progress * 100)) Prozent", "\(Int(job.progress * 100)) percent"))
                    Text(L("Läuft seit \(AppModel.duration(job.elapsedS))", "Running for \(AppModel.duration(job.elapsedS))")).plexFont(.subheadline).monospacedDigit().foregroundColor(theme.secondary)
                }
            }
            if job.needsApproval { TranscriptView(job: job) }
            if job.needsSpeaker == true { SpeakerChoiceView(job: job) }
            if job.state == "fertig", job.mode == "r" {
                StateLabel(severity: "ok", text: job.summary)                 // Referenz gemerkt: In der Session ist nichts geschehen
            } else if job.state == "fertig", let r = job.result {
                StateLabel(severity: "ok", text: job.summary)
                if r.verified == true {
                    StateLabel(severity: "ok", text: L("In Pro Tools nachgemessen: Das Ergebnis sitzt samplegenau.", "Verified in Pro Tools: the result is sample-accurate."))
                } else if r.verified == nil {
                    StateLabel(severity: "info", text: L("Auf der Spur des O-Tons kann Tiong die Position nicht nachmessen. Bitte höre die Stelle gegen.", "On the recording's track, Tiong cannot verify the position. Please listen to the passage to check."))
                }
                if let p = job.protection { ProtectionView(info: p) }
            }
            if job.state == "abgebrochen" { StateLabel(severity: "info", text: job.summary) }
            if let e = job.error { StateLabel(severity: "fehler", text: e.message) }
            if job.state == "wartet" {
                StateLabel(severity: "warnung", text: L("In Pro Tools läuft die Wiedergabe. Sobald du sie stoppst, setzt Tiong das Ergebnis ein. Bis dahin kannst du abbrechen.", "Pro Tools is playing. As soon as you stop playback, Tiong inserts the result. Until then, you can cancel."))
            }
            ForEach(job.warnings) { w in StateLabel(severity: w.severity, text: w.text) }
            if job.canCancel {
                TButton(L("Abbrechen", "Cancel")) { model.cancelJob() }.help(L("Abbrechen (Befehl-Punkt)", "Cancel (Command-Period)"))
            } else if job.state == "einsetzen" {
                Text(L("Dieser Schritt lässt sich nicht abbrechen.", "This step cannot be canceled.")).plexFont(.subheadline).foregroundColor(theme.secondary)
            }
        }
    }
}

/// Weg B: Transkript prüfen und ändern. Ohne Freigabe wird nichts gesprochen.
struct TranscriptView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    var job: Job

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(L("Bitte prüfe den Text. Was hier steht, wird neu gesprochen. Ändere Formulierungen, die die Person verraten könnten.",
                   "Please check the text. What is written here will be re-spoken. Change any wording that could identify the person."))
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            if model.segments.isEmpty {
                HStack(spacing: 8) { ProgressView().controlSize(.small); Text(L("Transkript wird geladen …", "Loading transcript …")).plexFont(.subheadline) }
                    .accessibilityElement(children: .combine)
            }
            ForEach($model.segments) { $seg in
                VStack(alignment: .leading, spacing: 3) {
                    Text(L("Abschnitt \(seg.index + 1) · bei \(time(seg.sessionStartS))", "Segment \(seg.index + 1) · at \(time(seg.sessionStartS))")).plexFont(.caption).monospacedDigit().foregroundColor(theme.secondary)
                        .accessibilityHidden(true)
                    TranscriptEditor(text: $seg.text, scale: scale, color: NSColor(theme.text),
                                     label: L("Abschnitt \(seg.index + 1) von \(model.segments.count), beginnt bei \(AppModel.duration(seg.sessionStartS)). Text",
                                             "Segment \(seg.index + 1) of \(model.segments.count), starts at \(AppModel.duration(seg.sessionStartS)). Text"))
                        .frame(height: 74 * scale).padding(4)
                        .background(theme.background)
                        .overlay(RoundedRectangle(cornerRadius: 5).stroke(theme.fieldBorder, lineWidth: max(theme.borderWidth, 1)))
                }
            }
            if let rest = job.approvalRemainingS {
                let left = AppModel.duration(rest < 120 ? rest : (rest / 60).rounded(.down) * 60)
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    StateLabel(severity: rest <= 120 ? "warnung" : "info",
                               text: L("Ohne Freigabe wird das Transkript in \(left) verworfen. Solange du am Text arbeitest, beginnt die Frist immer wieder neu.",
                                       "Without approval, the transcript will be discarded in \(left). As long as you keep working on the text, the time limit restarts."))
                    TButton(L("Frist verlängern", "Extend time limit")) { model.extendApproval() }.disabled(model.segments.isEmpty)
                        .help(L("Frist verlängern (Befehl-Umschalt-F)", "Extend time limit (Command-Shift-F)"))
                        .accessibilityHint(L("Sichert den Stand des Transkripts. Die Frist beginnt neu.", "Saves the current transcript. The time limit restarts."))
                }
            }
            Picker(L("Länge der neuen Fassung:", "Length of the new version:"), selection: $model.timing) {
                Text(L("So lang wie die markierte Stelle (Tempo gleichmäßig angepasst)", "Same length as selection (tempo adjusted evenly)")).tag("cliplaenge")
                Text(L("Natürliche Sprechlänge (Tempo unverändert)", "Natural speaking length (tempo unchanged)")).tag("natuerlich")
            }
            .pickerStyle(.radioGroup).plexFont(.body)
            .accessibilityHint(L("Die Pausen des Originals bleiben erhalten. Bei natürlicher Sprechlänge kann das Ergebnis länger oder kürzer sein als die markierte Stelle.",
                                 "The pauses of the original are kept. With natural speaking length, the result may be longer or shorter than the selection."))
            if let p = job.protection { ProtectionView(info: p) }
            Button(L("Freigeben und neu sprechen", "Approve and re-speak")) { model.approve() }
                .buttonStyle(PrimaryButton()).disabled(model.segments.isEmpty).help(L("Freigeben (Befehl-Umschalt-Eingabe)", "Approve (Command-Shift-Return)"))
        }
    }

    private func time(_ s: Double) -> String {
        let t = Int(s); return String(format: "%d:%02d:%02d", t / 3600, t / 60 % 60, t % 60)
    }
}
