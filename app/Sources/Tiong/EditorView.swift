import SwiftUI

/// Das Editor-Fenster (Expertenmodus). Alles, was die Maus kann, geht auch über Felder und Knöpfe – für Tastatur und VoiceOver.
struct EditorWindow: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.colorSchemeContrast) var contrast
    @Environment(\.accessibilityDifferentiateWithoutColor) var withoutColor

    var body: some View {
        let theme = Theme.resolve(model.appearance, increasedContrast: contrast == .increased, withoutColor: withoutColor)
        Group {
            if let ed = model.editor {
                EditorView(ed: ed)
            } else {
                VStack(spacing: 12) {
                    Text(L("Gerade ist keine Stelle im Editor.", "No section is in the editor right now.")).plexFont(.title3, .semibold)
                    Text(L("Wähle im Tiong-Fenster den Reiter „Editor“ und öffne dort die markierte Stelle.",
                           "In the Tiong window, choose the “Editor” tab and open the selected section there.")).plexFont(.body).foregroundColor(theme.secondary)
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .environment(\.theme, theme)
        .environment(\.fontScale, model.fontScale)
        .environment(\.openURL, OpenURLAction { _ in .discarded })
        .preferredColorScheme(theme.name == "hoher_kontrast" ? .dark : nil)
        .background(theme.background)
        .foregroundColor(theme.text)
        .frame(minWidth: 900, minHeight: 640)
        .id(model.uiLanguage)
    }
}

struct EditorView: View {
    @EnvironmentObject var model: AppModel
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    @State private var confirmDiscard = false

    var body: some View {
        VStack(spacing: 0) {
            topBar.padding(.horizontal, 14).padding(.vertical, 8)
            Rectangle().fill(theme.border).frame(height: theme.borderWidth)
            if let e = ed.error, ed.original != nil {
                HStack { StateLabel(severity: "fehler", text: e); Spacer(); TButton(L("Ausblenden", "Dismiss")) { ed.error = nil } }
                    .padding(.horizontal, 14).padding(.vertical, 6)
            }
            if let r = ed.remaining, r <= EditorModel.warnAt {
                HStack {
                    StateLabel(severity: "warnung", text: L("Ohne Änderung wird die Bearbeitung in \(Int(r / 60) + 1) Minuten verworfen.",
                                                            "Without a change, the editing will be discarded in \(Int(r / 60) + 1) minutes."))
                    Spacer()
                    TButton(L("Offen halten", "Keep open")) { ed.keepAlive(say: true) }
                }.padding(.horizontal, 14).padding(.vertical, 6)
            }
            if ed.original == nil, let e = ed.error {
                VStack(spacing: 12) {
                    StateLabel(severity: "fehler", text: L("Der Ton ließ sich nicht laden: ", "The audio could not be loaded: ") + e)
                    TButton(L("Erneut laden", "Load again")) { Task { await ed.load() } }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if ed.original == nil {
                VStack(spacing: 10) {
                    ProgressView().controlSize(.small)
                    Text(L("Der Ton wird geladen …", "Loading the audio …")).plexFont(.body)
                }.frame(maxWidth: .infinity, maxHeight: .infinity).accessibilityElement(children: .combine)
            } else {
                EditorCanvas(ed: ed).padding(.horizontal, 14).padding(.top, 8)
                navBar.padding(.horizontal, 14).padding(.vertical, 6)
                Rectangle().fill(theme.border).frame(height: theme.borderWidth)
                ScrollView {                        // große Schrift: die Felder brechen in weitere Zeilen um, statt abgeschnitten zu werden
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 240 * scale), spacing: 12, alignment: .top)], alignment: .leading, spacing: 12) {
                        SelectionPanel(ed: ed)
                        LayerPanel(ed: ed)
                        GainPanel(ed: ed)
                        CleanPanel(ed: ed)
                    }.padding(14)
                }
            }
            Rectangle().fill(theme.border).frame(height: theme.borderWidth)
            bottomBar.padding(.horizontal, 14).padding(.vertical, 10)
        }
        .task { if ed.info == nil { await ed.load() } }
        .onDisappear { ed.stop() }
        .background(shortcuts)
        .confirmationDialog(L("Bearbeitung verwerfen?", "Discard the editing?"), isPresented: $confirmDiscard) {
            Button(L("Verwerfen", "Discard"), role: .destructive) { ed.stop(); model.cancelJob() }
            Button(L("Weiter bearbeiten", "Keep editing"), role: .cancel) {}
        } message: {
            Text(L("Alle Änderungen gehen verloren. Die Session bleibt unverändert.", "All changes will be lost. The session stays unchanged."))
        }
    }

    /// Tastenkürzel ohne Befehlstaste (und Befehl-A, Befehl-Z) ruhen, solange ein Zahlenfeld den Fokus hat –
    /// sonst würden Tippen, Esc oder Rückgängig im Feld den Ton steuern.
    private var shortcuts: some View {
        Group {
            Button("") { ed.togglePlay() }.keyboardShortcut(.space, modifiers: [])
            Button("") { ed.loop.toggle() }.keyboardShortcut("l", modifiers: [])
            Button("") { ed.toggleAB() }.keyboardShortcut("b", modifiers: [])
            Button("") { ed.zoom(0.5) }.keyboardShortcut("=", modifiers: [])
            Button("") { ed.zoom(2) }.keyboardShortcut("-", modifiers: [])
            Button("") { ed.zoomToSelection() }.keyboardShortcut("z", modifiers: [])
            Button("") { ed.selectAll() }.keyboardShortcut("a", modifiers: .command)
            Button("") { ed.clearSelection() }.keyboardShortcut(.escape, modifiers: [])
            Button("") { ed.undo() }.keyboardShortcut("z", modifiers: .command).disabled(ed.info?.canUndo != true || ed.loading)
            Button("") { ed.redo() }.keyboardShortcut("z", modifiers: [.command, .shift]).disabled(ed.info?.canRedo != true || ed.loading)
        }
        .disabled(ed.textEditing)
        .opacity(0).frame(width: 0, height: 0).accessibilityHidden(true)
    }

    // --- Leisten ------------------------------------------------------------------------------
    private var topBar: some View {
        HStack(spacing: 10) {
            Button { ed.togglePlay() } label: {
                Label(ed.playing ? L("Stopp", "Stop") : L("Abspielen", "Play"), systemImage: ed.playing ? "stop.fill" : "play.fill").plexFont(.body, .semibold)
            }
            .help(L("Abspielen oder anhalten (Leertaste). Mit Auswahl spielt nur die Auswahl.", "Play or stop (Space). With a selection, only the selection plays."))
            Toggle(isOn: $ed.loop) { Text(L("Schleife", "Loop")).plexFont(.body) }
                .toggleStyle(.checkbox)
                .help(L("Die Auswahl immer wieder abspielen (L)", "Play the selection over and over (L)"))
            Picker(L("Hören", "Listen"), selection: Binding(get: { ed.showResult ? "b" : "a" }, set: { v in if (v == "b") != ed.showResult { ed.toggleAB() } })) {
                Text(L("A: Original", "A: Original")).tag("a")
                Text(L("B: Ergebnis", "B: Result")).tag("b")
            }
            .pickerStyle(.segmented).fixedSize()
            .help(L("Zwischen Original und Ergebnis wechseln, an derselben Stelle (B)", "Switch between original and result at the same position (B)"))
            if ed.listenPart != "mix" {
                Text(ed.listenPart == "differenz" ? L("Du hörst: was entfernt wurde", "You hear: what was removed")
                     : L("Du hörst: \(ed.layerName(String(ed.listenPart.dropFirst(6)))) allein", "You hear: \(ed.layerName(String(ed.listenPart.dropFirst(6)))) solo"))
                    .plexFont(.subheadline, .semibold).foregroundColor(theme.warning)
                TButton(L("Zurück zur Mischung", "Back to the mix")) { ed.listen("mix") }
            }
            Spacer()
            if ed.loading { ProgressView().controlSize(.small); Text(L("Wird berechnet …", "Computing …")).plexFont(.subheadline).foregroundColor(theme.secondary) }
            Text(position).plexFont(.body).monospacedDigit().accessibilityLabel(L("Position", "Position")).accessibilityValue(position)
        }
    }

    private var position: String { EditorModel.sec(ed.playhead ?? ed.cursor ?? ed.selStart ?? 0) }

    private var navBar: some View {
        HStack(spacing: 8) {
            TButton(L("Vergrößern", "Zoom in")) { ed.zoom(0.5) }
                .help(L("Zeit vergrößern (=)", "Zoom in on time (=)"))
            TButton(L("Verkleinern", "Zoom out")) { ed.zoom(2) }
                .help(L("Zeit verkleinern (-)", "Zoom out on time (-)"))
            TButton(L("Auf Auswahl zoomen", "Zoom to selection")) { ed.zoomToSelection() }
                .help(L("Auf die Auswahl zoomen; ohne Auswahl die ganze Stelle (Z)", "Zoom to the selection; without a selection, the whole section (Z)"))
            Slider(value: Binding(get: { ed.seconds - (ed.viewEnd - ed.viewStart) > 0 ? ed.viewStart / (ed.seconds - (ed.viewEnd - ed.viewStart)) : 0 },
                                  set: { v in let span = ed.viewEnd - ed.viewStart; ed.viewStart = v * (ed.seconds - span); ed.viewEnd = ed.viewStart + span }))
                .disabled(ed.viewEnd - ed.viewStart >= ed.seconds - 0.001)
                .accessibilityLabel(L("Sichtbarer Ausschnitt", "Visible section"))
                .accessibilityValue(L("\(EditorModel.sec(ed.viewStart)) bis \(EditorModel.sec(ed.viewEnd))", "\(EditorModel.sec(ed.viewStart)) to \(EditorModel.sec(ed.viewEnd))"))
            Text(L("Sichtbar: \(EditorModel.sec(ed.viewStart)) – \(EditorModel.sec(ed.viewEnd))", "Visible: \(EditorModel.sec(ed.viewStart)) – \(EditorModel.sec(ed.viewEnd))"))
                .plexFont(.subheadline).monospacedDigit().foregroundColor(theme.secondary)
        }
    }

    private var bottomBar: some View {
        HStack(spacing: 10) {
            TButton(L("Rückgängig", "Undo")) { ed.undo() }.disabled(ed.info?.canUndo != true || ed.loading)
            TButton(L("Wiederholen", "Redo")) { ed.redo() }.disabled(ed.info?.canRedo != true || ed.loading)
            Text(L("\(ed.info?.ops.count ?? 0) Bearbeitungen", "\(ed.info?.ops.count ?? 0) edits")).plexFont(.subheadline).foregroundColor(theme.secondary)
            Spacer()
            Text(L("Nichts wird gespeichert: Die Bearbeitung liegt nur im Arbeitsspeicher.", "Nothing is saved: the editing exists only in memory."))
                .plexFont(.caption).foregroundColor(theme.secondary)
            TButton(L("Verwerfen …", "Discard …")) { confirmDiscard = true }
                .keyboardShortcut(".", modifiers: .command)
                .help(L("Bearbeitung verwerfen, mit Rückfrage; die Session bleibt unverändert (Befehl-Punkt)", "Discard the editing, after a question; the session stays unchanged (Command-Period)"))
            Button { ed.stop(); model.finishEditor() } label: { Text(L("Fertig: In Pro Tools einsetzen", "Done: insert into Pro Tools")) }
                .buttonStyle(PrimaryButton()).keyboardShortcut(.return, modifiers: .command).disabled(ed.loading)
                .help(L("Ergebnis in Pro Tools einsetzen (Befehl-Eingabe)", "Insert the result into Pro Tools (Command-Return)"))
        }
    }
}

// --- Bild: Zeitleiste, Spektrogramm, Wellenform mit Gainline ------------------------------------
struct EditorCanvas: View {
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    @State private var dragStart: CGPoint?
    @State private var dragPoint: Int?
    @State private var lastClick: (Date, CGPoint)?
    @FocusState private var waveFocused: Bool
    @State private var commitTask: Task<Void, Never>?

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, specH = max(160, g.size.height - 150), waveH = 120.0
            VStack(spacing: 4) {
                ruler(width: w).frame(height: 18 * scale)
                spectrogram(width: w, height: specH)
                waveform(width: w, height: waveH)
            }
        }
        .frame(minHeight: 380)
    }

    private func x(_ t: Double, _ w: CGFloat) -> CGFloat { CGFloat((t - ed.viewStart) / max(0.001, ed.viewEnd - ed.viewStart)) * w }
    private func t(_ x: CGFloat, _ w: CGFloat) -> Double { min(ed.seconds, max(0, ed.viewStart + Double(x / max(1, w)) * (ed.viewEnd - ed.viewStart))) }

    private func ruler(width w: CGFloat) -> some View {
        let span = ed.viewEnd - ed.viewStart
        let step = [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60].first { span / $0 <= 12 } ?? 60
        let first = (ed.viewStart / step).rounded(.up) * step
        return Canvas { ctx, size in
            var tt = first
            while tt <= ed.viewEnd {
                let px = x(tt, size.width)
                ctx.fill(Path(CGRect(x: px, y: size.height - 5, width: 1, height: 5)), with: .color(theme.secondary))
                ctx.draw(Text(EditorModel.sec(tt)).font(.system(size: 11 * scale)).foregroundColor(theme.secondary), at: CGPoint(x: px + 2, y: size.height / 2 - 2), anchor: .leading)
                tt += step
            }
        }
        .accessibilityHidden(true)
    }

    // Spektrogramm: Ziehen wählt Zeit × Frequenz, Klicken setzt die Abspielposition.
    private func spectrogram(width w: CGFloat, height h: CGFloat) -> some View {
        let spec = ed.showResult ? ed.resultSpec : ed.originalSpec
        let img = ed.spectrumImage(width: Int(w), height: Int(h), gray: theme.name == "hoher_kontrast")
        return ZStack(alignment: .topLeading) {
            if let img { Image(decorative: img, scale: 1).resizable().interpolation(.none) } else { Rectangle().fill(theme.card) }
            overlays(width: w, height: h, spec: spec, freqBand: true)
            if let spec { freqLabels(spec, height: h) }
        }
        .frame(width: w, height: h)
        .clipped()
        .contentShape(Rectangle())
        .gesture(DragGesture(minimumDistance: 0).onChanged { v in
            let s = dragStart ?? v.startLocation; dragStart = s
            guard let spec, hypot(v.location.x - s.x, v.location.y - s.y) > 3 else { return }
            let a = t(min(s.x, v.location.x), w), b = t(max(s.x, v.location.x), w)
            let y0 = Double(min(s.y, v.location.y) / h), y1 = Double(max(s.y, v.location.y) / h)
            ed.selStart = a; ed.selEnd = b
            if y1 - y0 > 0.03 { ed.selHigh = spec.freq(atY: max(0, y0)); ed.selLow = spec.freq(atY: min(1, y1)) } else { ed.selLow = nil; ed.selHigh = nil }
        }.onEnded { v in
            if let s = dragStart, hypot(v.location.x - s.x, v.location.y - s.y) <= 3 { ed.clearSelection(); ed.cursor = t(v.location.x, w) }
            dragStart = nil
        })
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(ed.showResult ? L("Spektrogramm des Ergebnisses", "Spectrogram of the result") : L("Spektrogramm des Originals", "Spectrogram of the original"))
        .accessibilityValue(selectionText)
        .accessibilityHint(L("Mit der Maus ziehen wählt Zeit und Frequenz. Ohne Maus: Felder unter „Auswahl“.", "Drag with the mouse to select time and frequency. Without a mouse: fields under “Selection”."))
    }

    private var selectionText: String {
        guard ed.hasSelection else { return L("Keine Auswahl", "No selection") }
        var s = L("Auswahl \(EditorModel.sec(ed.selStart!)) bis \(EditorModel.sec(ed.selEnd!))", "Selection \(EditorModel.sec(ed.selStart!)) to \(EditorModel.sec(ed.selEnd!))")
        if let lo = ed.selLow, let hi = ed.selHigh { s += L(", \(EditorModel.hz(lo)) bis \(EditorModel.hz(hi))", ", \(EditorModel.hz(lo)) to \(EditorModel.hz(hi))") }
        return s
    }

    private func freqLabels(_ spec: Spectrum, height h: CGFloat) -> some View {
        Canvas { ctx, size in
            for f in [100.0, 1000.0, 5000.0, 10000.0] where f < spec.fmax() {
                let y = CGFloat(spec.y(ofFreq: f)) * size.height
                let label = ctx.resolve(Text(EditorModel.hz(f)).font(.system(size: 11 * scale, weight: .semibold)).foregroundColor(.white))
                let sz = label.measure(in: size)
                ctx.fill(Path(roundedRect: CGRect(x: 2, y: y - sz.height / 2 - 1, width: sz.width + 6, height: sz.height + 2), cornerRadius: 3), with: .color(.black.opacity(0.75)))
                ctx.draw(label, at: CGPoint(x: 5, y: y), anchor: .leading)
            }
        }.allowsHitTesting(false).accessibilityHidden(true)
    }

    /// Überhang abgedunkelt, Grenzen der Markierung aus Pro Tools, Auswahl, Abspielposition.
    /// Jede Linie zweimal: schwarz und breiter darunter, hell darüber – so bleibt sie auf hellen wie dunklen Stellen sichtbar.
    private func line(_ ctx: GraphicsContext, _ p: Path, _ color: Color, _ width: CGFloat, dash: [CGFloat] = []) {
        ctx.stroke(p, with: .color(.black.opacity(0.85)), style: StrokeStyle(lineWidth: width + 2, dash: dash))
        ctx.stroke(p, with: .color(color), style: StrokeStyle(lineWidth: width, dash: dash))
    }
    private func vline(_ x: CGFloat, _ h: CGFloat) -> Path { var p = Path(); p.move(to: CGPoint(x: x, y: 0)); p.addLine(to: CGPoint(x: x, y: h)); return p }

    private func overlays(width w: CGFloat, height h: CGFloat, spec: Spectrum?, freqBand: Bool) -> some View {
        Canvas { ctx, size in
            if let s = ed.info?.selectionS, s.count == 2 {
                let a = x(s[0], size.width), b = x(s[1], size.width)
                ctx.fill(Path(CGRect(x: 0, y: 0, width: max(0, a), height: size.height)), with: .color(.black.opacity(0.45)))
                ctx.fill(Path(CGRect(x: b, y: 0, width: max(0, size.width - b), height: size.height)), with: .color(.black.opacity(0.45)))
                for px in [a, b] { line(ctx, vline(px, size.height), .white, 1.5, dash: [4, 3]) }
            }
            if ed.hasSelection {
                var y0: CGFloat = 0, y1 = size.height
                if freqBand, let spec, let lo = ed.selLow, let hi = ed.selHigh { y0 = CGFloat(spec.y(ofFreq: hi)) * size.height; y1 = CGFloat(spec.y(ofFreq: lo)) * size.height }
                let r = CGRect(x: x(ed.selStart!, size.width), y: y0, width: x(ed.selEnd!, size.width) - x(ed.selStart!, size.width), height: y1 - y0)
                ctx.fill(Path(r), with: .color(theme.accent.opacity(0.22)))
                line(ctx, Path(r), theme.accent, 2)
                ctx.stroke(Path(r), with: .color(.white), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))   // erkennbar auch ohne Farbe
            }
            if let c = ed.cursor, !ed.hasSelection { line(ctx, vline(x(c, size.width), size.height), theme.accent, 1.5) }
            if let ph = ed.playhead { line(ctx, vline(x(ph, size.width), size.height), .white, 2) }
        }.allowsHitTesting(false)
    }

    // Wellenform mit Gainline: Doppelklick setzt einen Punkt, Ziehen am Punkt verschiebt ihn, Doppelklick auf einen Punkt löscht ihn.
    // Ziehen in der Fläche wählt Zeit (ganzes Band). Tastatur: ← → wählt einen Punkt, ↑ ↓ ändert ihn um 0,5 dB, Entf löscht.
    private static let dbTop = 12.0, dbBottom = -36.0
    private func yOf(_ db: Double, _ h: CGFloat) -> CGFloat { CGFloat((Self.dbTop - max(Self.dbBottom, db)) / (Self.dbTop - Self.dbBottom)) * h }
    private func dbOf(_ y: CGFloat, _ h: CGFloat) -> Double {
        let d = Self.dbTop - Double(y / h) * (Self.dbTop - Self.dbBottom)
        return d <= Self.dbBottom + 0.5 ? -60 : (d * 2).rounded() / 2            // ganz unten: stumm
    }

    private func waveform(width w: CGFloat, height h: CGFloat) -> some View {
        let env = ed.waveEnvelope(columns: Int(w))
        let pts = ed.points(for: ed.layer)
        return ZStack {
            Canvas { ctx, size in
                ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(theme.card))
                do {
                    var p = Path()
                    for (i, e) in env.enumerated() {
                        let mid = size.height / 2
                        p.addRect(CGRect(x: CGFloat(i), y: mid - CGFloat(e.1) * mid, width: 1, height: max(1, CGFloat(e.1 - e.0) * mid)))
                    }
                    ctx.fill(p, with: .color(theme.secondary))
                }
                // 0-dB-Linie und Gainline
                var zero = Path(); zero.move(to: CGPoint(x: 0, y: yOf(0, size.height))); zero.addLine(to: CGPoint(x: size.width, y: yOf(0, size.height)))
                ctx.stroke(zero, with: .color(theme.text.opacity(0.5)), style: StrokeStyle(lineWidth: 1, dash: [2, 4]))
                if !pts.isEmpty {
                    var line = Path()
                    for c in stride(from: 0, through: Int(size.width), by: 2) {
                        let y = yOf(gainlineDB(pts, at: t(CGFloat(c), size.width)), size.height)
                        if c == 0 { line.move(to: CGPoint(x: 0, y: y)) } else { line.addLine(to: CGPoint(x: CGFloat(c), y: y)) }
                    }
                    ctx.stroke(line, with: .color(theme.accent), lineWidth: 2.5)
                    for (i, p) in pts.enumerated() {
                        let c = CGPoint(x: x(p[0], size.width), y: yOf(p[1], size.height))
                        let r: CGFloat = i == ed.selectedPoint ? 7 : 5
                        let box = CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r)
                        ctx.fill(Path(ellipseIn: box), with: .color(i == ed.selectedPoint ? theme.accent : theme.card))
                        ctx.stroke(Path(ellipseIn: box), with: .color(theme.accent), lineWidth: 2)
                    }
                }
            }
            overlays(width: w, height: h, spec: nil, freqBand: false)
            VStack { HStack {
                Text(L("Gainline: \(ed.layerName(ed.layer))", "Gain line: \(ed.layerName(ed.layer))")).plexFont(.caption, .semibold)
                    .padding(.horizontal, 6).padding(.vertical, 2).background(theme.background.opacity(0.85)).clipShape(RoundedRectangle(cornerRadius: 4))
                Spacer()
            }; Spacer() }.padding(4).allowsHitTesting(false)
        }
        .frame(width: w, height: h)
        .clipped()
        .overlay(RoundedRectangle(cornerRadius: 2).stroke(waveFocused ? theme.accent : theme.border, lineWidth: waveFocused ? 2 : theme.borderWidth))
        .contentShape(Rectangle())
        .gesture(DragGesture(minimumDistance: 0).onChanged { v in
            if dragStart == nil {
                dragStart = v.startLocation
                dragPoint = pts.firstIndex { hypot(x($0[0], w) - v.startLocation.x, yOf($0[1], h) - v.startLocation.y) <= 9 }
                if let i = dragPoint { ed.selectedPoint = i }
            }
            guard let s = dragStart, hypot(v.location.x - s.x, v.location.y - s.y) > 3 else { return }
            if let i = dragPoint {
                ed.movePoint(i, t: t(v.location.x, w), db: dbOf(min(h, max(0, v.location.y)), h), commit: false)
            } else {
                ed.selStart = t(min(s.x, v.location.x), w); ed.selEnd = t(max(s.x, v.location.x), w); ed.selLow = nil; ed.selHigh = nil
            }
        }.onEnded { v in
            waveFocused = true
            defer { dragStart = nil; dragPoint = nil }
            guard let s = dragStart else { return }
            let moved = hypot(v.location.x - s.x, v.location.y - s.y) > 3
            if let i = dragPoint, moved { ed.movePoint(i, t: t(v.location.x, w), db: dbOf(min(h, max(0, v.location.y)), h), commit: true); return }
            guard !moved else { return }
            let now = Date()
            if let (d, p) = lastClick, now.timeIntervalSince(d) < 0.4, hypot(p.x - s.x, p.y - s.y) < 6 {     // Doppelklick
                lastClick = nil
                if let i = dragPoint ?? pts.firstIndex(where: { hypot(x($0[0], w) - s.x, yOf($0[1], h) - s.y) <= 9 }) { ed.deletePoint(i) }
                else { ed.addPoint(t: t(s.x, w), db: dbOf(s.y, h)) }
            } else {
                lastClick = (now, s)
                if dragPoint == nil { ed.clearSelection(); ed.cursor = t(s.x, w); ed.selectedPoint = nil }
            }
        })
        .focusable()
        .focused($waveFocused)
        .onMoveCommand { dir in keyMove(dir) }
        .onDeleteCommand { if let i = ed.selectedPoint { ed.deletePoint(i) } }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(L("Wellenform mit Gainline von \(ed.layerName(ed.layer))", "Waveform with gain line of \(ed.layerName(ed.layer))"))
        .accessibilityValue(pts.isEmpty ? L("Keine Punkte", "No points") : L("\(pts.count) Punkte", "\(pts.count) points") + (ed.selectedPoint.map { i in pts.indices.contains(i) ? L(", gewählt Punkt \(i + 1): \(EditorModel.sec(pts[i][0])), \(EditorModel.db(pts[i][1]))", ", selected point \(i + 1): \(EditorModel.sec(pts[i][0])), \(EditorModel.db(pts[i][1]))") : "" } ?? ""))
        .accessibilityHint(L("Pfeil links und rechts wählt einen Punkt, Pfeil hoch und runter ändert ihn um ein halbes Dezibel, Entfernen löscht ihn. Punkte setzen: Feld unter „Gainline“.",
                             "Left and right arrow select a point, up and down change it by half a decibel, Delete removes it. To add points: field under “Gain line”."))
    }

    private func keyMove(_ dir: MoveCommandDirection) {
        let pts = ed.points(for: ed.layer)
        guard !pts.isEmpty else {
            ed.say(L("Keine Punkte. Doppelklick in die Wellenform oder „Punkt hier setzen“ legt einen an.", "No points. Double-click in the waveform or “Add point here” creates one.")); return
        }
        func tell(_ i: Int) {
            ed.say(L("Punkt \(i + 1) von \(pts.count): \(EditorModel.sec(pts[i][0])), \(EditorModel.db(pts[i][1])).",
                     "Point \(i + 1) of \(pts.count): \(EditorModel.sec(pts[i][0])), \(EditorModel.db(pts[i][1]))."))
        }
        switch dir {
        case .left: let i = max(0, (ed.selectedPoint ?? pts.count) - 1); ed.selectedPoint = i; tell(i)
        case .right: let i = min(pts.count - 1, (ed.selectedPoint ?? -1) + 1); ed.selectedPoint = i; tell(i)
        case .up, .down:
            guard let i = ed.selectedPoint, pts.indices.contains(i) else { ed.selectedPoint = 0; tell(0); return }
            ed.movePoint(i, db: pts[i][1] + (dir == .up ? 0.5 : -0.5), commit: false)
            commitTask?.cancel()                                        // erst nach einer kurzen Pause rechnen lassen
            commitTask = Task { @MainActor in
                try? await Task.sleep(nanoseconds: 600_000_000)
                if !Task.isCancelled, let d = ed.draftPoints { ed.commitLine(d, say: L("Punkt \(i + 1): \(EditorModel.db(d[i][1])).", "Point \(i + 1): \(EditorModel.db(d[i][1])).")) }
            }
        @unknown default: break
        }
    }
}

// --- Bedienfelder ----------------------------------------------------------------------------------
private struct Panel<Content: View>: View {
    @Environment(\.theme) var theme
    var title: String
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).plexFont(.headline, .semibold).accessibilityAddTraits(.isHeader)
            content
        }
        .padding(12).frame(minWidth: 220, maxWidth: .infinity, alignment: .topLeading)
        .background(theme.card)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(theme.border, lineWidth: theme.borderWidth))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

/// Zahlenfeld für Sekunden, Hertz oder Dezibel; deutsches Komma erlaubt.
private struct NumberField: View {
    @Environment(\.fontScale) var scale
    @Environment(\.theme) var theme
    var ed: EditorModel
    var label: String
    var value: Double?
    var placeholder: String
    var set: (Double?) -> Void
    @State private var text = ""
    @FocusState private var focused: Bool
    var body: some View {
        HStack {
            Text(label).plexFont(.subheadline).frame(minWidth: 90 * scale, alignment: .leading).fixedSize()
            TextField(placeholder, text: $text)
                .textFieldStyle(.roundedBorder).frame(width: 100 * scale).focused($focused)
                .onSubmit { commit() }
                .accessibilityLabel(label)
        }
        .onAppear { text = fmt(value) }
        .onChange(of: value) { v in if !focused { text = fmt(v) } }
        .onChange(of: focused) { f in ed.textEditing = f; if !f { commit() } }
    }
    private func commit() {                                  // nur schicken, was sich wirklich geändert hat
        let raw = text.trimmingCharacters(in: .whitespaces)
        let v = Double(raw.replacingOccurrences(of: ",", with: "."))
        if v == nil && !raw.isEmpty {                        // kein stilles Löschen: alten Wert zurück und sagen, was erwartet wird
            text = fmt(value)
            ed.fail(L("„\(raw)“ ist keine Zahl. Bitte eine Zahl eingeben, zum Beispiel 1,25.", "“\(raw)” is not a number. Please enter a number, for example 1.25."))
            return
        }
        if v.map({ String(format: "%.2f", $0) }) != value.map({ String(format: "%.2f", $0) }) { set(v) } else { text = fmt(value) }
    }
    private func fmt(_ v: Double?) -> String { v.map { L(String(format: "%.2f", $0).replacingOccurrences(of: ".", with: ","), String(format: "%.2f", $0)) } ?? "" }
}

private struct SelectionPanel: View {
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    var body: some View {
        Panel(title: L("Auswahl", "Selection")) {
            NumberField(ed: ed, label: L("Von (s)", "From (s)"), value: ed.selStart, placeholder: L("Anfang", "start")) { v in
                ed.selStart = v.map { min(max(0, $0), ed.seconds) }; if ed.selEnd == nil, v != nil { ed.selEnd = ed.seconds } }
            NumberField(ed: ed, label: L("Bis (s)", "To (s)"), value: ed.selEnd, placeholder: L("Ende", "end")) { v in
                ed.selEnd = v.map { min(max(0, $0), ed.seconds) }; if ed.selStart == nil, v != nil { ed.selStart = 0 } }
            NumberField(ed: ed, label: L("Ab (Hz)", "From (Hz)"), value: ed.selLow, placeholder: L("ganzes Band", "full band")) { v in ed.selLow = v }
            NumberField(ed: ed, label: L("Bis (Hz)", "To (Hz)"), value: ed.selHigh, placeholder: L("ganzes Band", "full band")) { v in ed.selHigh = v }
            Text(ed.hasSelection ? L("Werkzeuge wirken in der Auswahl.", "Tools act within the selection.") : L("Ohne Auswahl wirken die Werkzeuge auf die ganze Stelle.", "Without a selection, the tools act on the whole section."))
                .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                TButton(L("Markierte Stelle", "Marked section")) { ed.selectMarked() }
                    .help(L("Genau die in Pro Tools markierte Stelle, ohne Überhang", "Exactly the section marked in Pro Tools, without handles"))
                TButton(L("Alles", "All")) { ed.selectAll() }.accessibilityLabel(L("Alles wählen", "Select all"))
                TButton(L("Keine", "None")) { ed.clearSelection() }.accessibilityLabel(L("Auswahl aufheben", "Clear selection"))
            }
        }
    }
}

private struct LayerPanel: View {
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    var body: some View {
        Panel(title: L("Ebenen", "Layers")) {
            Text(L("Zusammen ergeben sie das Original. „Allein“ spielt den unbearbeiteten Inhalt einer Ebene.", "Together they make up the original. “Solo” plays a layer's unedited content."))
                .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(ed.info?.layers ?? []) { l in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(l.name).plexFont(.body, .semibold)
                        Spacer()
                        let solo = ed.listenPart == "ebene:\(l.id)"
                        Button { ed.listen(solo ? "mix" : "ebene:\(l.id)"); if !ed.playing { ed.play() } } label: {
                            Label(L("Allein", "Solo"), systemImage: solo ? "headphones.circle.fill" : "headphones").plexFont(.subheadline)
                        }
                        .accessibilityLabel(L("\(l.name) allein hören", "Hear \(l.name) solo")).accessibilityAddTraits(solo ? .isSelected : [])
                    }
                    HStack(spacing: 6) {
                        TButton(L("Stumm", "Mute")) { ed.applyGain(-60, layer: l.id) }.accessibilityLabel(L("\(l.name) stumm", "Mute \(l.name)"))
                        TButton("−6 dB") { ed.applyGain(-6, layer: l.id) }.accessibilityLabel(L("\(l.name) 6 Dezibel leiser", "\(l.name) 6 decibels quieter"))
                        TButton("+3 dB") { ed.applyGain(3, layer: l.id) }.accessibilityLabel(L("\(l.name) 3 Dezibel lauter", "\(l.name) 3 decibels louder"))
                    }.disabled(ed.loading)
                }
                .padding(.vertical, 2)
            }
            Divider()
            TButton(ed.listenPart == "differenz" ? L("Mischung hören", "Hear the mix") : L("Hören, was entfernt wurde", "Hear what was removed")) {
                ed.listen(ed.listenPart == "differenz" ? "mix" : "differenz"); if !ed.playing { ed.play() }
            }
        }
    }
}

private struct GainPanel: View {
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    var body: some View {
        Panel(title: L("Pegel und Gainline", "Level and gain line")) {
            Picker(L("Ebene", "Layer"), selection: $ed.layer) {
                Text(L("Alles", "Everything")).tag("alle")
                ForEach(ed.info?.layers ?? []) { l in Text(l.name).tag(l.id) }
            }
            .onChange(of: ed.layer) { _ in ed.selectedPoint = nil; ed.draftPoints = nil }
            Stepper(value: $ed.gainDB, in: (ed.info?.gainMinDb ?? -60)...(ed.info?.gainMaxDb ?? 12), step: 1) {
                Text(L("Pegel: ", "Level: ") + EditorModel.db(ed.gainDB)).plexFont(.body).monospacedDigit()
            }.accessibilityLabel(L("Pegel", "Level")).accessibilityValue(EditorModel.db(ed.gainDB))
            Stepper(value: $ed.fadeMs, in: 0...500, step: 10) { Text(L("Blende: \(Int(ed.fadeMs)) ms", "Fade: \(Int(ed.fadeMs)) ms")).plexFont(.subheadline) }
            TButton(ed.hasSelection ? L("Auf Auswahl anwenden", "Apply to selection") : L("Auf ganze Stelle anwenden", "Apply to whole section")) { ed.applyGain() }
                .keyboardShortcut("g", modifiers: .command).disabled(ed.loading)
                .help(L("Pegel der gewählten Ebene ändern (Befehl-G)", "Change the level of the chosen layer (Command-G)"))
            Divider()
            Text(L("Gainline: Doppelklick in die Wellenform setzt einen Punkt, ziehen verschiebt, Doppelklick auf einen Punkt löscht.",
                   "Gain line: double-click in the waveform adds a point, drag moves it, double-click on a point deletes it."))
                .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            let pts = ed.points(for: ed.layer)
            if let i = ed.selectedPoint, pts.indices.contains(i) {
                Text(L("Punkt \(i + 1) von \(pts.count)", "Point \(i + 1) of \(pts.count)")).plexFont(.subheadline, .semibold)
                NumberField(ed: ed, label: L("Zeit (s)", "Time (s)"), value: pts[i][0], placeholder: "") { v in if let v { ed.movePoint(i, t: v, commit: true) } }
                Stepper(value: Binding(get: { pts[i][1] }, set: { ed.movePoint(i, db: $0, commit: true) }), in: -60...12, step: 0.5) {
                    Text(EditorModel.db(pts[i][1])).plexFont(.body).monospacedDigit()
                }.accessibilityLabel(L("Pegel des Punkts", "Level of the point")).accessibilityValue(EditorModel.db(pts[i][1]))
                TButton(L("Punkt löschen", "Delete point")) { ed.deletePoint(i) }
            }
            Divider()
            Text(L("Lautheit ausgleichen: Tiong misst die Sprache (wie „Momentary“, 400 ms) und schlägt eine Gainline für „Alles“ vor. Der Abstand zum Ziel wird als fester Grundpegel ausgeglichen; von den Schwankungen nur, was über 1,5 dB hinausgeht, damit es natürlich klingt. Pausen werden nicht angehoben. Die Punkte lassen sich danach verschieben.",
                   "Level loudness: Tiong measures the speech (like “momentary”, 400 ms) and suggests a gain line for “Everything”. The distance to the target is evened out as a fixed base level; of the fluctuations only what exceeds 1.5 dB, so it sounds natural. Pauses are not raised. You can move the points afterwards."))
                .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            Toggle(L("Auf Ziellautheit bringen", "Bring to target loudness"), isOn: $ed.levelToTarget)
            if ed.levelToTarget {
                Stepper(value: $ed.levelTarget, in: -40...(-10), step: 1) {
                    Text(L("Ziel: \(EditorModel.lufs(ed.levelTarget))", "Target: \(EditorModel.lufs(ed.levelTarget))")).plexFont(.body).monospacedDigit()
                }.accessibilityLabel(L("Ziellautheit der Sprache", "Target loudness of the speech")).accessibilityValue(EditorModel.lufs(ed.levelTarget))
                if ed.levelTarget != -23 {
                    TButton(L("Zurück auf −23 LUFS", "Back to −23 LUFS")) { ed.levelTarget = -23 }
                }
            } else {
                Text(L("Die Stelle behält ihre mittlere Lautheit; nur die Schwankungen werden ausgeglichen.", "The section keeps its average loudness; only the fluctuations are evened out."))
                    .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Stepper(value: $ed.levelMaxDB, in: 1...12, step: 1) {
                Text(L("Schwankungen höchstens um \(Int(ed.levelMaxDB)) dB ausgleichen", "Even out fluctuations by at most \(Int(ed.levelMaxDB)) dB")).plexFont(.body).monospacedDigit()
            }.accessibilityLabel(L("Größter Ausgleich von Schwankungen", "Largest correction of fluctuations")).accessibilityValue(EditorModel.db(ed.levelMaxDB))
            VStack(alignment: .leading, spacing: 2) {
                Text(L("Reaktion: \(EditorModel.sec1(ed.levelWindow))", "Response: \(EditorModel.sec1(ed.levelWindow))")).plexFont(.body).monospacedDigit()
                Slider(value: $ed.levelWindow, in: 0.2...5.0, step: 0.1) {
                    Text(L("Reaktion", "Response"))
                } minimumValueLabel: { Text(L("schnell", "fast")).plexFont(.caption) } maximumValueLabel: { Text(L("langsam", "slow")).plexFont(.caption) }
                    .labelsHidden()
                    .accessibilityLabel(L("Wie schnell die Lautheitskorrektur arbeitet", "How fast the loudness correction works"))
                    .accessibilityValue(L("\(EditorModel.sec1(ed.levelWindow)), \(ed.levelWindow < 0.5 ? "schnell, fast jedes Wort" : ed.levelWindow < 2 ? "mittel, Satzteile" : "langsam, ganze Sätze und Absätze")",
                                          "\(EditorModel.sec1(ed.levelWindow)), \(ed.levelWindow < 0.5 ? "fast, almost every word" : ed.levelWindow < 2 ? "medium, phrases" : "slow, whole sentences and paragraphs")"))
                Text(L("Schnell gleicht fast jedes Wort an, langsam nur ganze Sätze und Absätze. Gilt beim nächsten Ausgleichen.",
                       "Fast evens out almost every word, slow only whole sentences and paragraphs. Applies the next time you level."))
                    .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            }
            TButton(ed.hasSelection ? L("Lautheit in Auswahl ausgleichen", "Level loudness in selection") : L("Lautheit ausgleichen", "Level loudness")) { ed.levelLoudness() }
                .keyboardShortcut("l", modifiers: [.command, .shift]).disabled(ed.loading)
                .help(L("Gainline für gleichmäßige Sprachlautheit vorschlagen; ersetzt die Linie von „Alles“ (Befehl-Umschalt-L)",
                        "Suggest a gain line for even speech loudness; replaces the line of “Everything” (Command-Shift-L)"))
            if let r = ed.levelResult {
                Text(r).plexFont(.subheadline).monospacedDigit().fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                TButton(L("Punkt hier setzen", "Add point here")) { ed.addPoint(t: ed.playhead ?? ed.cursor ?? ed.selStart ?? 0, db: ed.gainDB) }
                    .help(L("Setzt einen Punkt an der Abspielposition mit dem eingestellten Pegel", "Adds a point at the play position with the set level"))
                TButton(L("Linie entfernen", "Remove line")) { ed.clearLine() }.disabled(pts.isEmpty)
            }.disabled(ed.loading)
        }
    }
}

private struct CleanPanel: View {
    @ObservedObject var ed: EditorModel
    @Environment(\.theme) var theme
    var body: some View {
        Panel(title: L("Rauschen und Brummen", "Noise and hum")) {
            Text(L("Die Ebene „Geräusch“ leiser machen ist die schnelle Rauschminderung. Für gleichmäßiges Rauschen geht es auch klassisch mit Profil:",
                   "Turning down the “Noise” layer is the quick noise reduction. For steady noise, the classic way with a profile also works:"))
                .plexFont(.caption).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            TButton(L("Auswahl als Rauschprofil merken", "Remember selection as noise profile")) { ed.rememberProfile() }.disabled(!ed.hasSelection)
            if let p = ed.profile {
                Text(L("Profil: \(EditorModel.sec(p.0)) – \(EditorModel.sec(p.1))", "Profile: \(EditorModel.sec(p.0)) – \(EditorModel.sec(p.1))")).plexFont(.subheadline)
                Stepper(value: $ed.profileDB, in: -40...(-3), step: 1) { Text(L("Rauschen höchstens um \(Int(-ed.profileDB)) dB senken", "Lower noise by at most \(Int(-ed.profileDB)) dB")).plexFont(.body).monospacedDigit() }
                    .accessibilityLabel(L("Stärke der Rauschminderung", "Strength of the noise reduction")).accessibilityValue(EditorModel.db(ed.profileDB))
                TButton(L("Rauschminderung anwenden", "Apply noise reduction")) { ed.applyProfile() }.disabled(ed.loading)
            }
            Divider()
            Picker(L("Netzbrummen", "Mains hum"), selection: $ed.humHz) { Text("50 Hz").tag(50.0); Text("60 Hz").tag(60.0) }.pickerStyle(.segmented)
            Stepper(value: $ed.humHarmonics, in: 1...20) { Text(L("Oberwellen: \(ed.humHarmonics)", "Harmonics: \(ed.humHarmonics)")).plexFont(.body) }
            TButton(L("Brummen entfernen", "Remove hum")) { ed.applyHum() }.disabled(ed.loading)
        }
    }
}

/// Reiter „Editor“ im Hauptfenster: Stelle öffnen, oder zum offenen Editor-Fenster wechseln.
struct EditorStart: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.theme) var theme
    @Environment(\.openWindow) var openWindow

    var body: some View {
        if let j = model.job, j.mode == "e", j.state == "bearbeitung" {
            Card(title: L("Bearbeitung läuft", "Editing in progress")) {
                Text(L("Die Stelle ist im Editor-Fenster. Wenn du fertig bist, setzt „Fertig“ dort das Ergebnis in Pro Tools ein.",
                       "The section is in the editor window. When you are done, “Done” there inserts the result into Pro Tools."))
                    .plexFont(.body).fixedSize(horizontal: false, vertical: true)
                TButton(L("Editor-Fenster zeigen", "Show editor window")) { openWindow(id: "editor") }
            }
        } else if !model.busy {
            Card(title: L("Editor", "Editor")) {
                Text(L("Tiong zerlegt die markierte Stelle in Ebenen: Geräusch, jede erkannte Stimme und den Rest. Im Editor-Fenster machst du einzelne Ebenen leiser oder lauter – auch nur in einem Zeit- und Frequenzbereich –, ziehst eine Gainline, nimmst Rauschen mit Profil und Netzbrummen heraus und hörst Original und Ergebnis im Wechsel.",
                       "Tiong splits the selected section into layers: noise, each recognized voice and the rest. In the editor window you make single layers quieter or louder – also only in a time and frequency range –, draw a gain line, remove noise with a profile and mains hum, and switch between original and result while listening."))
                    .plexFont(.body).fixedSize(horizontal: false, vertical: true)
                Text(L("Höchstens 5 Minuten. Die Ebenen zu berechnen dauert etwa zweimal so lange wie die Stelle. Wo du nichts änderst, bleibt das Original unverändert; der Editor verfremdet nicht.",
                       "At most 5 minutes. Computing the layers takes about twice as long as the section. Where you change nothing, the original stays unchanged; the editor does not disguise."))
                    .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Card(title: L("Ergebnis einsetzen", "Insert result")) {
                Picker(L("Wohin das Ergebnis eingesetzt wird", "Where the result is inserted"), selection: $model.placement) {
                    Text(L("Auf neuer Spur direkt unter dem O-Ton", "On a new track directly below the recording")).tag("new_track")
                    Text(L("Auf der Spur des O-Tons, das Original wird überdeckt", "On the recording's track, covering the original")).tag("replace")
                }
                .pickerStyle(.radioGroup).labelsHidden().plexFont(.body)
            }
            HStack(spacing: 12) {
                Button(L("Markierte Stelle im Editor öffnen", "Open selection in editor")) { model.startEditor() }
                    .buttonStyle(PrimaryButton()).disabled(!model.canEdit).help(L("Im Editor öffnen (Befehl-Eingabe)", "Open in editor (Command-Return)"))
                if model.context == nil {
                    Text(model.contextHint.map { L("Zum Starten: ", "To start: ") + $0 } ?? L("Zum Starten fehlt ein markierter O-Ton.", "To start, select a recording."))
                        .plexFont(.subheadline).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
                } else if model.status?.engines?.editor == false {
                    Text(L("Der Editor ist in dieser Installation nicht vorhanden.", "The editor is not available in this installation.")).plexFont(.subheadline).foregroundColor(theme.secondary)
                }
            }
        }
    }
}
