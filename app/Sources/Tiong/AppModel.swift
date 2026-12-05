import AppKit
import AVFoundation
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    enum Phase: Equatable { case starting, running, failed(String) }
    struct PronEntry: Identifiable, Equatable { let id = UUID(); var from: String; var to: String }

    @Published var phase: Phase = .starting
    @Published var reconnecting = false          // der Dienst antwortet gerade nicht, die App fragt weiter
    @Published var status: Status?
    @Published var context: PTContext?
    @Published var contextHint: String?
    @Published var voices: [Voice] = []
    @Published var modes: Modes?
    @Published var segments: [Segment] = [] {
        didSet {
            if segments.isEmpty != oldValue.isEmpty { protectWindows() }
            if !segments.isEmpty, !oldValue.isEmpty, segments != oldValue { autosave() }      // getippt, nicht geladen
        }
    }
    private var saveTask: Task<Void, Never>?
    @Published var mcp: McpSettings?
    @Published var appearance = "system"
    @Published var speech: SpeechSettings?                          // Klang der Sprachsynthese in Weg B (GET/PUT /v1/settings/speech)
    @Published var appearanceChoices: [AppearanceChoice] = []
    @Published var pronunciation: [PronEntry] = []
    @Published var docs: [String: Document] = [:]
    @Published var alert: String?
    @Published var previewing = false            // die Hörprobe läuft
    @Published var previewLoading = false
    @Published var showSettings = false
    @Published var settingsTab = "einstellungen"
    @Published var showQuitQuestion = false

    // Auswahl, die über Neustarts erhalten bleibt. Die Platzierung gehört bewusst nicht dazu: „Original überdecken“ soll niemand erben.
    private static let store = UserDefaults.standard
    @Published var voiceID = store.string(forKey: "stimme") ?? "" { didSet { Self.store.set(voiceID, forKey: "stimme") } }
    @Published var mode = store.string(forKey: "weg") == "b" ? "b" : "a" { didSet { Self.store.set(mode, forKey: "weg") } }
    @Published var timing = store.string(forKey: "laenge") == "natuerlich" ? "natuerlich" : "cliplaenge" { didSet { Self.store.set(timing, forKey: "laenge") } }
    @Published var fontScale = min(2.0, max(1.0, store.object(forKey: "schrift") as? Double ?? 1.0)) { didSet { Self.store.set(fontScale, forKey: "schrift") } }
    @Published var placement = "new_track"

    let backend = Backend()
    private var loop: Task<Void, Never>?
    private var player: AVAudioPlayer?
    private var previewTask: Task<Void, Never>?
    private var failures = 0
    private var announced: [String: String] = [:]
    private var warnedDeadline = false

    var job: Job? { status?.job }
    var busy: Bool { job?.active == true }
    var voiceKnown: Bool { voices.contains { $0.id == voiceID } }
    /// Lieblingsstimmen, in der Reihenfolge der Stimmenliste. Gespeichert im Dienst (GET/PUT /v1/settings/favorites).
    @Published var favorites: [String] = []
    /// Auswahlliste: erst die Favoriten, dann die übrigen Stimmen – jeweils in der Reihenfolge des Dienstes.
    var favoriteVoices: [Voice] { voices.filter { favorites.contains($0.id) } }
    var otherVoices: [Voice] { voices.filter { !favorites.contains($0.id) } }
    func isFavorite(_ id: String) -> Bool { favorites.contains(id) }
    var canStart: Bool { phase == .running && !reconnecting && !busy && context != nil && voiceKnown && !showSettings }

    // --- Start, Abfrage, Ende ---------------------------------------------------------
    func boot() {
        guard loop == nil, Sandbox.active else { return }      // ohne Netzsperre startet auch der Dienst nicht
        phase = .starting
        loop = Task {
            do { try await backend.start() } catch { phase = .failed(APIErrorText.of(error)); loop = nil; return }
            phase = .running; failures = 0; reconnecting = false
            while !Task.isCancelled {
                await refresh()
                if case .failed = phase { break }
                try? await Task.sleep(nanoseconds: busy ? 400_000_000 : 1_500_000_000)
            }
            loop = nil
        }
    }

    func retry() { loop?.cancel(); loop = nil; status = nil; context = nil; segments = []; boot() }

    func shutdown() { stopPreview(); loop?.cancel(); backend.stop() }

    private func refresh() async {
        let s: Status
        do { s = try await backend.get("/v1/status") }
        catch {
            // Eine verpasste Antwort ist kein Ausfall: weiter fragen, solange der Dienstprozess lebt.
            failures += 1
            if (error as? APIError)?.code == "antwort_unlesbar" { fail(APIErrorText.of(error)); return }
            if !backend.alive || failures >= 20 {
                fail("Der Tiong-Dienst hat sich beendet. Ein laufender Auftrag ist damit abgebrochen; ob in Pro Tools schon etwas eingesetzt wurde, siehst du in der Session. Bitte starte den Dienst neu.")
            } else if failures >= 2 && !reconnecting {
                reconnecting = true; announce("verbindung", "Der Tiong-Dienst antwortet gerade nicht. Tiong versucht es weiter.")
            }
            return
        }
        failures = 0
        if reconnecting { reconnecting = false; announce("verbindung", "Der Tiong-Dienst antwortet wieder.") }
        let before = status
        status = s
        if before != nil {                                     // Wechsel ansagen, nicht den ersten Stand
            if before?.network != s.network { announce("netz", s.network.stateText) }
            if before?.protools.code != s.protools.code { announce("protools", s.protools.stateText) }
            if before?.mcp != s.mcp { announce("mcp", s.mcp.stateText) }
        }
        await loadStatic()
        if let j = s.job {
            if j.needsApproval && segments.isEmpty {
                segments = (try? await backend.get("/v1/jobs/\(j.id)/transcript") as Transcript)?.segments ?? []
            }
            if !j.needsApproval && !segments.isEmpty { segments = [] }      // Wortlaut nicht länger halten als nötig
            if before?.job?.state != j.state || before?.job?.id != j.id {
                warnedDeadline = false
                announce("auftrag", ([j.error?.message ?? j.summary] + j.warnings.map { Theme.word($0.severity) + ": " + $0.text }).joined(separator: " "))
            }
            if let rest = j.approvalRemainingS, rest <= 120, !warnedDeadline {
                warnedDeadline = true
                announce("frist", "Hinweis: Das Transkript wird in \(Self.duration(rest)) verworfen, wenn du es nicht freigibst oder die Frist verlängerst.")
            }
        }
        if !busy { await refreshContext(s) }
    }

    private func fail(_ text: String) {
        phase = .failed(text); reconnecting = false; segments = []; stopPreview(); backend.stop()
        announce("verbindung", "Fehler: " + text)
    }

    /// Lädt nach, was noch fehlt – jedes Stück für sich, damit ein Fehlschlag die anderen nicht mitreißt.
    private func loadStatic() async {
        if voices.isEmpty, let v: Voices = try? await backend.get("/v1/voices") {
            voices = v.voices
            favorites = v.voices.filter { $0.favorite == true }.map(\.id)
            if voiceID.isEmpty { voiceID = voices.first?.id ?? "" }      // eine gespeicherte Wahl wird nie still ersetzt
        }
        if modes == nil { modes = try? await backend.get("/v1/modes") }
        if appearanceChoices.isEmpty, let a: AppearanceSettings = try? await backend.get("/v1/settings/appearance") {
            appearance = a.appearance; appearanceChoices = a.choices ?? []
        }
        if speech == nil { speech = try? await backend.get("/v1/settings/speech") }
        if mcp == nil {
            mcp = try? await backend.get("/v1/settings/mcp")
            if let p: Pronunciation = try? await backend.get("/v1/settings/pronunciation") {
                pronunciation = p.entries.sorted { $0.key.localizedCaseInsensitiveCompare($1.key) == .orderedAscending }.map { PronEntry(from: $0.key, to: $0.value) }
            }
        }
    }

    private func refreshContext(_ s: Status) async {
        guard s.protools.code == "bereit" else { context = nil; contextHint = s.protools.stateText; return }
        do { context = try await backend.get("/v1/protools/context"); contextHint = nil }
        catch { context = nil; contextHint = APIErrorText.of(error) }
    }

    // --- Ansagen und Schutz des Fensters ------------------------------------------------
    /// Ansage für VoiceOver: Wechsel werden vorgelesen, auch wenn der Fokus woanders liegt. Je Thema nicht zweimal dasselbe.
    func announce(_ topic: String, _ text: String, high: Bool = true) {
        guard announced[topic] != text, let w = NSApp.mainWindow ?? NSApp.windows.first else { return }
        announced[topic] = text
        NSAccessibility.post(element: w, notification: .announcementRequested,
                             userInfo: [.announcement: text, .priority: (high ? NSAccessibilityPriorityLevel.high : .medium).rawValue])
    }

    /// Solange ein Transkript im Fenster steht, bittet die App das System, das Fenster aus Bildschirmaufnahmen und
    /// Bildschirmfreigaben herauszuhalten. Ob jedes Aufnahmeprogramm das beachtet, ist nicht geprüft.
    private func protectWindows() {
        for w in NSApp.windows { w.sharingType = segments.isEmpty ? .readOnly : .none }
        if segments.isEmpty { PlainTextView.clearCopied() }
    }

    static func duration(_ seconds: Double) -> String {
        let s = Int(seconds.rounded())
        func n(_ v: Int, _ one: String, _ many: String) -> String { "\(v) \(v == 1 ? one : many)" }
        if s < 60 { return n(s, "Sekunde", "Sekunden") }
        return s % 60 == 0 ? n(s / 60, "Minute", "Minuten") : n(s / 60, "Minute", "Minuten") + " und " + n(s % 60, "Sekunde", "Sekunden")
    }

    private func run(_ work: @escaping () async throws -> Void) {
        Task {
            do { try await work() } catch { let t = APIErrorText.of(error); alert = t; announced["fehler"] = nil; announce("fehler", "Fehler: " + t) }
            await refresh()
        }
    }

    // --- Vorhören -----------------------------------------------------------------------
    /// Spielt die Hörprobe der gewählten Ersatzstimme. Ein zweiter Druck hält sie an.
    func togglePreview() {
        if previewing || previewLoading { stopPreview(); return }
        startPreview()
    }

    /// Hörprobe beim Wechseln der Stimme: Pfeil hoch und runter in der Stimmliste spielt jede Stimme sofort an.
    @Published var autoPreview = store.object(forKey: "sofortVorhoeren") as? Bool ?? true { didSet { Self.store.set(autoPreview, forKey: "sofortVorhoeren") } }

    /// Auswahl durch den Benutzer (Liste, Maus oder Pfeiltasten). Programmatische Wechsel gehen nicht hier durch und spielen nichts ab.
    func selectVoice(_ id: String) {
        guard id != voiceID, voices.contains(where: { $0.id == id }) else { return }
        voiceID = id
        stopPreview()
        if autoPreview && !busy { startPreview(delay: 0.15) }        // kurz warten: Wer schnell weiterblättert, lädt nicht jede Probe
    }

    private func startPreview(delay: Double = 0) {
        guard voiceKnown else { return }
        let id = voiceID
        previewLoading = true
        previewTask = Task {
            do {
                if delay > 0 { try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000)) }
                if Task.isCancelled { return }
                let data = try await backend.data("/v1/voices/\(id)/preview")
                if Task.isCancelled { return }
                let p = try AVAudioPlayer(data: data)        // aus dem Arbeitsspeicher, keine Datei
                guard p.play() else { throw APIError(code: "hoerprobe", message: "Die Hörprobe lässt sich nicht abspielen. Bitte prüfe die Tonausgabe dieses Rechners.", status: 0) }
                player = p; previewLoading = false; previewing = true
                try? await Task.sleep(nanoseconds: UInt64((p.duration + 0.2) * 1_000_000_000))
                if !Task.isCancelled { stopPreview() }
            } catch {
                previewLoading = false
                let t = error is APIError ? APIErrorText.of(error) : "Die Hörprobe lässt sich nicht abspielen. Bitte prüfe die Tonausgabe dieses Rechners."
                alert = t; announced["fehler"] = nil; announce("fehler", "Fehler: " + t)
            }
        }
    }

    func stopPreview() {
        previewTask?.cancel(); previewTask = nil
        player?.stop(); player = nil
        if previewing { previewing = false }
        if previewLoading { previewLoading = false }
    }

    // --- Auftrag ------------------------------------------------------------------------
    func startJob() {
        struct Req: Encodable { var mode: String; var voice: String; var placement: String }
        guard canStart else { return }
        segments = []
        stopPreview()
        run { self.status?.job = try await self.backend.send("POST", "/v1/jobs", Req(mode: self.mode, voice: self.voiceID, placement: self.placement)) }
    }

    func cancelJob() {
        guard let j = job, j.canCancel else { return }
        struct Empty: Encodable {}
        run { self.status?.job = try await self.backend.send("POST", "/v1/jobs/\(j.id)/cancel", Empty()) }
    }

    private struct Texts: Encodable { var segments: [String] }

    func approve() {
        guard let j = job, j.needsApproval, !segments.isEmpty else { return }
        saveTask?.cancel()
        struct Approval: Encodable { let timing: String }           // „cliplaenge“ oder „natuerlich“
        let texts = segments.map(\.text)
        run {
            let _: Transcript = try await self.backend.send("PUT", "/v1/jobs/\(j.id)/transcript", Texts(segments: texts))
            self.status?.job = try await self.backend.send("POST", "/v1/jobs/\(j.id)/approve", Approval(timing: self.timing))
            self.segments = []
        }
    }

    /// Zwei Sekunden nach der letzten Änderung sichert die App den Text im Dienst. Damit beginnt die Frist neu:
    /// Sie läuft nur ab, wenn niemand am Text arbeitet.
    private func autosave() {
        saveTask?.cancel()
        saveTask = Task {
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            guard !Task.isCancelled, let j = job, j.needsApproval, !segments.isEmpty else { return }
            let _: Transcript? = try? await backend.send("PUT", "/v1/jobs/\(j.id)/transcript", Texts(segments: segments.map(\.text)))
            warnedDeadline = false
        }
    }

    func chooseMode(_ m: String) {
        mode = m
        announce("weg", m == "a" ? "Weg A gewählt: Stimme umwandeln." : "Weg B gewählt: Transkript neu sprechen.", high: false)
    }

    /// Sichert den Stand des Transkripts im Dienst; damit beginnt die Frist bis zum Verwerfen neu.
    func extendApproval() {
        guard let j = job, j.needsApproval, !segments.isEmpty else { return }
        let texts = segments.map(\.text)
        warnedDeadline = false
        run {
            let _: Transcript = try await self.backend.send("PUT", "/v1/jobs/\(j.id)/transcript", Texts(segments: texts))
            self.announced["frist"] = nil; self.announce("frist", "Die Frist wurde verlängert.", high: false)
        }
    }

    // --- Einstellungen ------------------------------------------------------------------
    func openSettings(_ tab: String = "einstellungen") { settingsTab = tab; showSettings = true }

    func changeFont(_ step: Int) {
        fontScale = step == 0 ? 1.0 : min(2.0, max(1.0, ((fontScale + 0.1 * Double(step)) * 10).rounded() / 10))
        announce("schrift", "Schriftgröße \(Int((fontScale * 100).rounded())) Prozent.", high: false)
    }

    func loadDoc(_ id: String) {
        guard docs[id] == nil else { return }
        run { self.docs[id] = try await self.backend.get("/v1/docs/\(id)") }
    }

    func setFavorite(_ id: String, _ on: Bool) {
        struct Req: Encodable { var voices: [String] }
        let before = favorites
        favorites = voices.map(\.id).filter { $0 == id ? on : favorites.contains($0) }
        let wanted = favorites
        run {
            do {
                let f: Favorites = try await self.backend.send("PUT", "/v1/settings/favorites", Req(voices: wanted))
                self.favorites = self.voices.map(\.id).filter { f.voices.contains($0) }
            } catch { self.favorites = before; throw error }        // nichts anzeigen, was nicht gespeichert ist
            let name = self.voices.first { $0.id == id }?.name ?? id
            self.announced["favorit"] = nil
            self.announce("favorit", on ? "\(name) ist als Favorit markiert." : "\(name) ist kein Favorit mehr.", high: false)
        }
    }

    /// Speichert die Klangregler; aufgerufen, wenn ein Regler losgelassen wird, nicht bei jeder Zwischenstellung.
    func saveSpeech() {
        guard let value = speech else { return }
        run {
            let saved: SpeechSettings = try await self.backend.send("PUT", "/v1/settings/speech", value)
            self.speech = saved
        }
    }

    func setAppearance(_ value: String) {
        struct Req: Encodable { var appearance: String }
        appearance = value
        run { let _: AppearanceSettings = try await self.backend.send("PUT", "/v1/settings/appearance", Req(appearance: value)) }
    }

    /// level: nil schaltet den MCP-Server aus. Wer eine Stufe einschaltet, hat den zugehörigen Warnhinweis gerade bestätigt.
    func setMcp(level: String?) {
        struct Req: Encodable { var enabled: Bool; var level: String; var warningAcknowledged: Bool; var contentWarningAcknowledged: Bool }
        run {
            self.mcp = try await self.backend.send("PUT", "/v1/settings/mcp",
                Req(enabled: level != nil, level: level ?? "steuerung", warningAcknowledged: level != nil, contentWarningAcknowledged: level == "inhalte"))
        }
    }

    func savePronunciation() {
        struct Req: Encodable { var entries: [String: String] }
        // Doppelte und halbe Einträge meldet der Dienst; hier wird nichts still verworfen.
        var entries: [String: String] = [:]
        for e in pronunciation where !(e.from + e.to).trimmingCharacters(in: .whitespaces).isEmpty {
            let key = e.from.trimmingCharacters(in: .whitespaces)
            if entries[key] != nil { alert = "Das Wort „\(key)“ steht mehrfach im Aussprache-Wörterbuch. Bitte entferne einen der Einträge."; return }
            entries[key] = e.to
        }
        run {
            let _: Pronunciation = try await self.backend.send("PUT", "/v1/settings/pronunciation", Req(entries: entries))
            self.announced["woerterbuch"] = nil; self.announce("woerterbuch", "Das Aussprache-Wörterbuch ist gesichert.", high: false)
        }
    }
}
