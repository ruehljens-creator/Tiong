import SwiftUI

struct JobView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    var job: Job

    var body: some View {
        Card(title: job.active ? "Verarbeitung" : "Ergebnis") {
            // Welcher Weg und welche Stimme gelten – auch während die Auswahl ausgeblendet ist.
            Text("Weg \(job.mode.uppercased()) · Ersatzstimme „\(job.voice.name)“").plexFont(.subheadline).foregroundColor(theme.secondary)
            if job.active {
                if let step = job.step {
                    Text("Schritt \(step) von \(job.steps): \(job.stateText)").plexFont(.body, .medium)
                }
                if !job.needsApproval {
                    ProgressView(value: job.progress).tint(theme.accent)
                        .accessibilityLabel(job.stateText).accessibilityValue("\(Int(job.progress * 100)) Prozent")
                    Text("Läuft seit \(AppModel.duration(job.elapsedS))").plexFont(.subheadline).monospacedDigit().foregroundColor(theme.secondary)
                }
            }
            if job.needsApproval { TranscriptView(job: job) }
            if job.state == "fertig", let r = job.result {
                StateLabel(severity: "ok", text: job.summary)
                if r.verified == true {
                    StateLabel(severity: "ok", text: "In Pro Tools nachgemessen: Das Ergebnis sitzt samplegenau.")
                } else if r.verified == nil {
                    StateLabel(severity: "info", text: "Auf der Spur des O-Tons kann Tiong die Position nicht nachmessen. Bitte höre die Stelle gegen.")
                }
                if let p = job.protection { ProtectionView(info: p) }
            }
            if job.state == "abgebrochen" { StateLabel(severity: "info", text: job.summary) }
            if let e = job.error { StateLabel(severity: "fehler", text: e.message) }
            if job.state == "wartet" {
                StateLabel(severity: "warnung", text: "In Pro Tools läuft die Wiedergabe. Sobald du sie stoppst, setzt Tiong das Ergebnis ein. Bis dahin kannst du abbrechen.")
            }
            ForEach(job.warnings) { w in StateLabel(severity: w.severity, text: w.text) }
            if job.canCancel {
                TButton("Abbrechen") { model.cancelJob() }.help("Abbrechen (Befehl-Punkt)")
            } else if job.state == "einsetzen" {
                Text("Dieser Schritt lässt sich nicht abbrechen.").plexFont(.subheadline).foregroundColor(theme.secondary)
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
            Text("Bitte prüfe den Text. Was hier steht, wird neu gesprochen. Ändere Formulierungen, die die Person verraten könnten.")
                .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            if model.segments.isEmpty {
                HStack(spacing: 8) { ProgressView().controlSize(.small); Text("Transkript wird geladen …").plexFont(.subheadline) }
                    .accessibilityElement(children: .combine)
            }
            ForEach($model.segments) { $seg in
                VStack(alignment: .leading, spacing: 3) {
                    Text("Abschnitt \(seg.index + 1) · bei \(time(seg.sessionStartS))").plexFont(.caption).monospacedDigit().foregroundColor(theme.secondary)
                        .accessibilityHidden(true)
                    TranscriptEditor(text: $seg.text, scale: scale, color: NSColor(theme.text),
                                     label: "Abschnitt \(seg.index + 1) von \(model.segments.count), beginnt bei \(AppModel.duration(seg.sessionStartS)). Text")
                        .frame(height: 74 * scale).padding(4)
                        .background(theme.background)
                        .overlay(RoundedRectangle(cornerRadius: 5).stroke(theme.fieldBorder, lineWidth: max(theme.borderWidth, 1)))
                }
            }
            if let rest = job.approvalRemainingS {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    StateLabel(severity: rest <= 120 ? "warnung" : "info",
                               text: "Ohne Freigabe wird das Transkript in \(AppModel.duration(rest < 120 ? rest : (rest / 60).rounded(.down) * 60)) verworfen. Solange du am Text arbeitest, beginnt die Frist immer wieder neu.")
                    TButton("Frist verlängern") { model.extendApproval() }.disabled(model.segments.isEmpty).help("Frist verlängern (Befehl-Umschalt-F)")
                        .accessibilityHint("Sichert den Stand des Transkripts. Die Frist beginnt neu.")
                }
            }
            Picker("Länge der neuen Fassung:", selection: $model.timing) {
                Text("So lang wie die markierte Stelle (Tempo gleichmäßig angepasst)").tag("cliplaenge")
                Text("Natürliche Sprechlänge (Tempo unverändert)").tag("natuerlich")
            }
            .pickerStyle(.radioGroup).plexFont(.body)
            .accessibilityHint("Die Pausen des Originals bleiben erhalten. Bei natürlicher Sprechlänge kann das Ergebnis länger oder kürzer sein als die markierte Stelle.")
            if let p = job.protection { ProtectionView(info: p) }
            Button("Freigeben und neu sprechen") { model.approve() }
                .buttonStyle(PrimaryButton()).disabled(model.segments.isEmpty).help("Freigeben (Befehl-Umschalt-Eingabe)")
        }
    }

    private func time(_ s: Double) -> String {
        let t = Int(s); return String(format: "%d:%02d:%02d", t / 3600, t / 60 % 60, t % 60)
    }
}
