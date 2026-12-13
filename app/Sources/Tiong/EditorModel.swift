import Accelerate
import AVFoundation
import SwiftUI

// Expertenmodus: Der Editor zeigt und hört, der Dienst rechnet (backend/tiong/editor.py). Ton kommt nur über die
// lokale API in den Arbeitsspeicher; nichts wird auf die Platte geschrieben.

struct EditorLayer: Codable, Equatable, Identifiable { var id: String; var name: String }
struct EditorOp: Codable, Equatable {
    var type: String; var layer: String?; var db: Double?; var t0: Double?; var t1: Double?; var f0: Double?; var f1: Double?
    var fadeMs: Double?; var points: [[Double]]?; var p0: Double?; var p1: Double?; var hz: Double?; var harmonics: Int?
}
struct EditorInfo: Codable, Equatable {
    var seconds: Double; var sampleRate: Int; var channels: Int; var layers: [EditorLayer]; var ops: [EditorOp]
    var canUndo: Bool; var canRedo: Bool; var selectionS: [Double]; var remainingS: Double?; var gainMinDb: Double; var gainMaxDb: Double
}

/// Ton als Mono-Folge zum Zeichnen; die Wiedergabe nutzt die WAV-Bytes unverändert (alle Kanäle).
struct EditorAudio {
    var wav: Data
    var mono: [Float]
    var sampleRate: Double
    var seconds: Double { Double(mono.count) / sampleRate }

    /// Liest WAV mit 32-Bit-Gleitkomma (so liefert der Dienst) aus dem Speicher.
    static func parse(_ data: Data) -> EditorAudio? {
        func u32(_ o: Int) -> Int { Int(data[o]) | Int(data[o + 1]) << 8 | Int(data[o + 2]) << 16 | Int(data[o + 3]) << 24 }
        func u16(_ o: Int) -> Int { Int(data[o]) | Int(data[o + 1]) << 8 }
        guard data.count > 44, data.prefix(4) == Data("RIFF".utf8) || data.prefix(4) == Data("RF64".utf8) else { return nil }
        var o = 12, ch = 1, sr = 48000, bits = 32, fmt = 3
        while o + 8 <= data.count {
            let id = String(decoding: data[o..<o + 4], as: UTF8.self)
            var size = u32(o + 4)
            if id == "fmt " { fmt = u16(o + 8); ch = u16(o + 10); sr = u32(o + 12); bits = u16(o + 22); if fmt == 0xFFFE { fmt = u16(o + 32) } }
            if id == "data" {
                if size == 0xFFFFFFFF || o + 8 + size > data.count { size = data.count - o - 8 }    // RF64 oder abgeschnitten
                guard fmt == 3, bits == 32, ch > 0 else { return nil }
                let frames = size / (4 * ch)
                var mono = [Float](repeating: 0, count: frames)
                data.withUnsafeBytes { raw in
                    let p = raw.baseAddress!.advanced(by: o + 8).assumingMemoryBound(to: Float.self)
                    mono.withUnsafeMutableBufferPointer { m in
                        for c in 0..<ch {
                            var scale = 1 / Float(ch)
                            vDSP_vsma(p + c, vDSP_Stride(ch), &scale, m.baseAddress!, 1, m.baseAddress!, 1, vDSP_Length(frames))
                        }
                    }
                }
                return EditorAudio(wav: data, mono: mono, sampleRate: Double(sr))
            }
            o += 8 + size + (size & 1)
        }
        return nil
    }
}

/// Spektrogramm (dB je Bild und Band) und Wellenform-Hüllkurve, einmal je Ton gerechnet.
struct Spectrum {
    var db: [Float]; var frames: Int; var bins: Int; var hop: Int; var sampleRate: Double; var top: Float
    static let fft = 2048

    static func compute(_ x: [Float], sampleRate: Double) -> Spectrum {
        let nfft = fft, bins = nfft / 2
        let hop = max(256, x.count / 8000)                         // höchstens rund 8000 Bilder: lange Stellen bleiben leicht
        let frames = max(1, (x.count - nfft) / hop + 1)
        var out = [Float](repeating: -120, count: frames * bins)
        guard x.count >= nfft else { return Spectrum(db: out, frames: frames, bins: bins, hop: hop, sampleRate: sampleRate, top: 0) }
        let log2n = vDSP_Length(log2(Double(nfft)))
        let setup = vDSP_create_fftsetup(log2n, FFTRadix(kFFTRadix2))!
        defer { vDSP_destroy_fftsetup(setup) }
        var win = [Float](repeating: 0, count: nfft); vDSP_hann_window(&win, vDSP_Length(nfft), Int32(vDSP_HANN_NORM))
        let chunks = max(1, ProcessInfo.processInfo.activeProcessorCount)
        out.withUnsafeMutableBufferPointer { op in
            let base = op.baseAddress!
            DispatchQueue.concurrentPerform(iterations: chunks) { c in
                var buf = [Float](repeating: 0, count: nfft), re = [Float](repeating: 0, count: bins), im = [Float](repeating: 0, count: bins)
                var mag = [Float](repeating: 0, count: bins)
                let lo = frames * c / chunks, hi = frames * (c + 1) / chunks
                for f in lo..<hi {
                    x.withUnsafeBufferPointer { xp in vDSP_vmul(xp.baseAddress! + f * hop, 1, win, 1, &buf, 1, vDSP_Length(nfft)) }
                    re.withUnsafeMutableBufferPointer { rp in im.withUnsafeMutableBufferPointer { ip in
                        var sp = DSPSplitComplex(realp: rp.baseAddress!, imagp: ip.baseAddress!)
                        buf.withUnsafeBufferPointer { bp in bp.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: bins) { vDSP_ctoz($0, 2, &sp, 1, vDSP_Length(bins)) } }
                        vDSP_fft_zrip(setup, &sp, 1, log2n, FFTDirection(FFT_FORWARD))
                        vDSP_zvmags(&sp, 1, &mag, 1, vDSP_Length(bins))
                    } }
                    var eps: Float = 1e-12; vDSP_vsadd(mag, 1, &eps, &mag, 1, vDSP_Length(bins))
                    var one: Float = 1; vDSP_vdbcon(mag, 1, &one, &mag, 1, vDSP_Length(bins), 0)
                    mag.withUnsafeBufferPointer { mp in (base + f * bins).update(from: mp.baseAddress!, count: bins) }
                }
            }
        }
        var top: Float = 0; vDSP_maxv(out, 1, &top, vDSP_Length(out.count))
        return Spectrum(db: out, frames: frames, bins: bins, hop: hop, sampleRate: sampleRate, top: top)
    }

    /// Frequenzachse logarithmisch von 20 Hz bis zur halben Abtastrate: y (0 oben … 1 unten) ↔ Hertz.
    static let fmin = 20.0
    func fmax() -> Double { sampleRate / 2 }
    func freq(atY y: Double) -> Double { Spectrum.fmin * pow(fmax() / Spectrum.fmin, 1 - y) }
    func y(ofFreq f: Double) -> Double { 1 - log(max(f, Spectrum.fmin) / Spectrum.fmin) / log(fmax() / Spectrum.fmin) }

    /// Bild eines Zeitausschnitts. palette: Farbskala; ohne Farbe (hoher Kontrast) als Graustufen.
    func image(from t0: Double, to t1: Double, width: Int, height: Int, gray: Bool) -> CGImage? {
        guard width > 0, height > 0 else { return nil }
        var px = [UInt8](repeating: 0, count: width * height * 4)
        let f0d = t0 * sampleRate / Double(hop), f1d = t1 * sampleRate / Double(hop)
        let binHz = sampleRate / Double(Spectrum.fft)
        var rowBin = [Int](repeating: 0, count: height)
        for row in 0..<height { rowBin[row] = min(bins - 1, max(1, Int(freq(atY: (Double(row) + 0.5) / Double(height)) / binHz))) }
        px.withUnsafeMutableBufferPointer { pp in
            let p = pp.baseAddress!
            DispatchQueue.concurrentPerform(iterations: width) { col in
                let a = Int(f0d + (f1d - f0d) * Double(col) / Double(width)), b = max(a + 1, Int(f0d + (f1d - f0d) * Double(col + 1) / Double(width)))
                for row in 0..<height {
                    var v: Float = -200
                    let bin = rowBin[row]
                    let lo = min(max(0, a), frames - 1), hi = max(lo + 1, min(frames, b))   // am Rand nie ein leerer oder umgekehrter Bereich
                    for f in lo..<hi { v = max(v, db[f * bins + bin]) }
                    let u = min(max((v - top + 90) / 90, 0), 1)              // −90…0 dB unter dem Lautesten
                    let i = (row * width + col) * 4
                    if gray {
                        let g = UInt8(255 * u); p[i] = g; p[i + 1] = g; p[i + 2] = g
                    } else {                                                  // dunkelblau → violett → orange → hellgelb
                        p[i] = UInt8(255 * min(1, u * 1.6)); p[i + 1] = UInt8(255 * max(0, min(1, u * 1.6 - 0.6))); p[i + 2] = UInt8(255 * max(0, min(1, 0.35 + 0.5 * u - max(0, u - 0.5) * 1.6)))
                    }
                    p[i + 3] = 255
                }
            }
        }
        guard let ctx = CGContext(data: &px, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                                  space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        return ctx.makeImage()
    }
}

/// Hüllkurve (Minimum und Maximum je Spalte) für die Wellenform.
func envelope(_ x: [Float], sampleRate: Double, from t0: Double, to t1: Double, columns: Int) -> [(Float, Float)] {
    guard columns > 0, !x.isEmpty else { return [] }
    var out = [(Float, Float)](repeating: (0, 0), count: columns)
    let a0 = t0 * sampleRate, span = (t1 - t0) * sampleRate
    for c in 0..<columns {
        let a = max(0, min(x.count, Int(a0 + span * Double(c) / Double(columns)))), b = max(a, min(x.count, Int(a0 + span * Double(c + 1) / Double(columns))))
        if b > a {
            var lo: Float = 0, hi: Float = 0
            x.withUnsafeBufferPointer { p in vDSP_minv(p.baseAddress! + a, 1, &lo, vDSP_Length(b - a)); vDSP_maxv(p.baseAddress! + a, 1, &hi, vDSP_Length(b - a)) }
            out[c] = (lo, hi)
        }
    }
    return out
}

/// Gainline in dB zur Zeit t – wie im Dienst (editor.line): weich zwischen den Punkten, davor und danach der Randwert.
func gainlineDB(_ pts: [[Double]], at t: Double) -> Double {
    guard let first = pts.first, let last = pts.last else { return 0 }
    if t <= first[0] { return first[1] }
    if t >= last[0] { return last[1] }
    for i in 0..<(pts.count - 1) where t >= pts[i][0] && t <= pts[i + 1][0] {
        let span = pts[i + 1][0] - pts[i][0]
        let r = span > 0 ? (t - pts[i][0]) / span : 0
        return pts[i][1] + (pts[i + 1][1] - pts[i][1]) * (0.5 - 0.5 * cos(.pi * r))
    }
    return last[1]
}

@MainActor
final class EditorModel: ObservableObject {
    let jobID: String
    private let backend: Backend
    @Published var info: EditorInfo?
    @Published var original: EditorAudio?
    @Published var result: EditorAudio?
    @Published var originalSpec: Spectrum?
    @Published var resultSpec: Spectrum?
    @Published var loading = true                    // Ton wird geholt oder neu gerechnet
    @Published var error: String?

    // Ansicht
    @Published var showResult = true                 // A/B: Ergebnis (B) oder Original (A) – Bild und Wiedergabe
    @Published var viewStart = 0.0
    @Published var viewEnd = 0.0
    // Auswahl (Zeit in Sekunden ab Beginn der Bearbeitung; Frequenz optional)
    @Published var selStart: Double?
    @Published var selEnd: Double?
    @Published var selLow: Double?
    @Published var selHigh: Double?
    // Werkzeuge
    @Published var layer = "alle"                    // Ziel für Pegel und Gainline
    @Published var gainDB = -12.0
    @Published var fadeMs = 20.0
    @Published var profile: (Double, Double)?
    @Published var profileDB = -20.0
    @Published var humHz = 50.0
    @Published var humHarmonics = 8
    @Published var levelMaxDB = 12.0                 // Lautheit ausgleichen: höchstens so viel anheben oder absenken
    @Published var levelWindow = 0.7                 // … und so schnell: über so viele Sekunden Sprache gemittelt
    @Published var levelToTarget = UserDefaults.standard.object(forKey: "editor.zielAn") as? Bool ?? true {
        didSet { UserDefaults.standard.set(levelToTarget, forKey: "editor.zielAn") }
    }
    @Published var levelTarget = UserDefaults.standard.object(forKey: "editor.ziellautheit") as? Double ?? -23 {   // LUFS der Sprache
        didSet { UserDefaults.standard.set(levelTarget, forKey: "editor.ziellautheit") }
    }
    @Published var levelResult: String?              // Messung des letzten Ausgleichs, zum Lesen im Feld
    @Published var selectedPoint: Int?
    @Published var draftPoints: [[Double]]?          // Gainline, während sie gezogen wird (noch nicht geschickt)
    // Wiedergabe
    @Published var playing = false
    @Published var loop = false
    @Published var playhead: Double?
    @Published var cursor: Double?
    @Published var textEditing = false               // ein Zahlenfeld hat den Fokus: Tastenkürzel ohne Befehlstaste ruhen                   // Klick ins Bild: hier beginnt die Wiedergabe
    @Published var listenPart = "mix"                // mix (A/B) oder ebene:<id> oder differenz
    private var player: AVAudioPlayer?
    private var playerPart = ""
    private var playRange: (Double, Double) = (0, 0)
    private var timer: Timer?
    private var soloCache: [String: Data] = [:]
    private var imageCache: (key: String, image: CGImage?)?
    private var envCache: (key: String, env: [(Float, Float)])?

    /// Bild des sichtbaren Ausschnitts – nur neu gerechnet, wenn sich Ausschnitt, Größe oder Ton ändern (nicht bei jeder Abspielposition).
    func spectrumImage(width: Int, height: Int, gray: Bool) -> CGImage? {
        guard let spec = showResult ? resultSpec : originalSpec else { return nil }
        let key = "\(showResult)|\(spec.frames)|\(spec.top)|\(viewStart)|\(viewEnd)|\(width)|\(height)|\(gray)|\(info?.ops.count ?? 0)"
        if let c = imageCache, c.key == key { return c.image }
        let img = spec.image(from: viewStart, to: viewEnd, width: width, height: height, gray: gray)
        imageCache = (key, img)
        return img
    }

    func waveEnvelope(columns: Int) -> [(Float, Float)] {
        guard let a = showResult ? result : original else { return [] }
        let key = "\(showResult)|\(a.mono.count)|\(viewStart)|\(viewEnd)|\(columns)|\(info?.ops.count ?? 0)|\(resultSpec?.top ?? 0)"
        if let c = envCache, c.key == key { return c.env }
        let e = envelope(a.mono, sampleRate: a.sampleRate, from: viewStart, to: viewEnd, columns: columns)
        envCache = (key, e)
        return e
    }

    init(jobID: String, backend: Backend, announce: @escaping (String, Bool) -> Void) {
        self.jobID = jobID; self.backend = backend; self.speak = announce
        clock = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in Task { @MainActor in self?.checkDeadline() } }
    }
    deinit { clock?.invalidate() }

    private let speak: (String, Bool) -> Void
    private func announce(_ t: String) { speak(t, false) }
    func say(_ t: String) { speak(t, false) }
    /// Fehler sichtbar und mit Vorrang hörbar.
    func fail(_ text: String) { error = text; speak(L("Fehler: ", "Error: ") + text, true) }

    // --- Frist: Nach 60 Minuten ohne Zugriff verwirft der Dienst die Bearbeitung. Ab 5 Minuten Rest warnt das Fenster. ---
    @Published var remaining: Double?
    private var deadline: Date?
    private var warned = false
    private var clock: Timer?
    static let warnAt = 300.0
    private func setInfo(_ i: EditorInfo) {
        info = i
        if let r = i.remainingS { deadline = Date().addingTimeInterval(r); remaining = r; warned = false }
    }
    private func checkDeadline() {
        guard let d = deadline else { return }
        remaining = max(0, d.timeIntervalSinceNow)
        if let r = remaining, r <= Self.warnAt, !warned {
            warned = true
            speak(L("Hinweis: Die Bearbeitung wird in \(Int(r / 60) + 1) Minuten verworfen, wenn du nichts änderst. „Offen halten“ verlängert die Frist.",
                    "Note: The editing will be discarded in \(Int(r / 60) + 1) minutes unless you change something. “Keep open” extends the time limit."), true)
        }
    }
    /// Meldet sich beim Dienst; damit beginnt die Frist neu (auch beim Abhören, das sonst nur im Speicher der App läuft).
    func keepAlive(say: Bool = false) {
        Task {
            do {
                let i: EditorInfo = try await backend.get("/v1/jobs/\(jobID)/editor")
                if draftPoints == nil { setInfo(i) } else if let r = i.remainingS { deadline = Date().addingTimeInterval(r); remaining = r; warned = false }
                if say { announce(L("Die Bearbeitung bleibt weitere 60 Minuten offen.", "The editing stays open for another 60 minutes.")) }
            } catch { fail(APIErrorText.of(error)) }
        }
    }

    var seconds: Double { info?.seconds ?? original?.seconds ?? 0 }
    var hasSelection: Bool { if let a = selStart, let b = selEnd { return b - a > 0.005 } else { return false } }
    var layerName: (String) -> String { { id in id == "alle" ? L("Alles", "Everything") : self.info?.layers.first { $0.id == id }?.name ?? id } }

    /// Gültige Gainline der gewählten Ebene: die zuletzt gesetzte (wie im Dienst).
    func points(for layer: String) -> [[Double]] {
        if layer == self.layer, let d = draftPoints { return d }
        return info?.ops.last { $0.type == "gainline" && $0.layer == layer }?.points ?? []
    }

    // --- Laden -------------------------------------------------------------------------------
    func load() async {
        loading = true
        do {
            error = nil
            let i: EditorInfo = try await backend.get("/v1/jobs/\(jobID)/editor")
            setInfo(i)
            viewStart = 0; viewEnd = i.seconds
            let o = try await fetch("original")
            original = o
            originalSpec = await Task.detached(priority: .userInitiated) { Spectrum.compute(o.mono, sampleRate: o.sampleRate) }.value
            result = o; resultSpec = originalSpec                 // ohne Bearbeitung ist das Ergebnis das Original
            loading = false
            announce(L("Editor bereit. \(i.layers.count) Ebenen: ", "Editor ready. \(i.layers.count) layers: ") + i.layers.map(\.name).joined(separator: ", ") + ".")
        } catch {
            loading = false; fail(APIErrorText.of(error))
        }
    }

    private func fetch(_ part: String, _ t0: Double? = nil, _ t1: Double? = nil) async throws -> EditorAudio {
        var q = [URLQueryItem(name: "part", value: part)]
        if let t0 { q.append(URLQueryItem(name: "t0", value: String(t0))) }
        if let t1 { q.append(URLQueryItem(name: "t1", value: String(t1))) }
        let d = try await backend.data("/v1/jobs/\(jobID)/editor/audio", query: q, timeout: 300)
        guard let a = EditorAudio.parse(d) else {
            throw APIError(code: "ton_unlesbar", message: L("Der Ton aus dem Tiong-Dienst ist nicht lesbar. Bitte versuche es erneut.", "The audio from the Tiong service cannot be read. Please try again."), status: 0)
        }
        return a
    }

    /// Nach jeder Änderung: neuen Stand holen und das Ergebnis neu zeichnen.
    private func apply(_ change: @escaping () async throws -> EditorInfo, say: String) {
        let wasPlaying = playing, pos = player?.currentTime
        stop()
        loading = true
        Task {
            do {
                let i = try await change()
                setInfo(i); draftPoints = nil; soloCache = [:]
                let r = try await fetch("ergebnis")
                result = r
                resultSpec = await Task.detached(priority: .userInitiated) { Spectrum.compute(r.mono, sampleRate: r.sampleRate) }.value
                loading = false
                announce(say)
                if wasPlaying { play(from: pos.map { $0 + playRange.0 }) }
            } catch {
                loading = false; draftPoints = nil
                fail(APIErrorText.of(error))
            }
        }
    }

    func send(_ op: EditorOp, say: String) {
        apply({ try await self.backend.send("POST", "/v1/jobs/\(self.jobID)/editor/ops", op) }, say: say)
    }

    func undo() {
        guard info?.canUndo == true else { return }
        levelResult = nil
        struct E: Encodable {}
        apply({ try await self.backend.send("POST", "/v1/jobs/\(self.jobID)/editor/undo", E()) }, say: L("Rückgängig gemacht.", "Undone."))
    }

    func redo() {
        guard info?.canRedo == true else { return }
        struct E: Encodable {}
        apply({ try await self.backend.send("POST", "/v1/jobs/\(self.jobID)/editor/redo", E()) }, say: L("Wiederhergestellt.", "Redone."))
    }

    // --- Werkzeuge -----------------------------------------------------------------------------
    private func range() -> (Double, Double) { hasSelection ? (selStart!, selEnd!) : (0, seconds) }
    private func rangeText() -> String {
        hasSelection ? L("in der Auswahl", "in the selection") : L("auf der ganzen Stelle", "on the whole section")
    }

    func applyGain(_ db: Double? = nil, layer target: String? = nil) {
        let (a, b) = range(), l = target ?? layer, g = db ?? gainDB
        var op = EditorOp(type: "gain", layer: l, db: g, t0: a, t1: b, fadeMs: fadeMs)
        if hasSelection, let lo = selLow, let hi = selHigh { op.f0 = lo; op.f1 = hi }
        send(op, say: L("\(layerName(l)): \(Self.db(g)) \(rangeText()).", "\(layerName(l)): \(Self.db(g)) \(rangeText())."))
    }

    func rememberProfile() {
        guard hasSelection else { return }
        profile = (selStart!, selEnd!)
        announce(L("Rauschprofil gemerkt: \(Self.sec(selStart!)) bis \(Self.sec(selEnd!)).", "Noise profile remembered: \(Self.sec(selStart!)) to \(Self.sec(selEnd!))."))
    }

    func applyProfile() {
        guard let p = profile else { return }
        let (a, b) = range()
        send(EditorOp(type: "profil", db: profileDB, t0: a, t1: b, p0: p.0, p1: p.1),
             say: L("Rauschminderung mit Profil \(rangeText()), höchstens \(Self.db(profileDB)).", "Noise reduction with profile \(rangeText()), at most \(Self.db(profileDB))."))
    }

    func applyHum() {
        let (a, b) = range()
        send(EditorOp(type: "brumm", t0: a, t1: b, hz: humHz, harmonics: humHarmonics),
             say: L("Brummfilter \(Int(humHz)) Hertz \(rangeText()).", "Hum filter \(Int(humHz)) hertz \(rangeText())."))
    }

    // --- Gainline ------------------------------------------------------------------------------
    func commitLine(_ pts: [[Double]], say: String) {
        let sorted = pts.sorted { $0[0] < $1[0] }
        draftPoints = sorted
        send(EditorOp(type: "gainline", layer: layer, points: sorted), say: say)
    }

    func addPoint(t: Double, db: Double) {
        var pts = points(for: layer)
        let p = [min(max(0, t), seconds), min(max(info?.gainMinDb ?? -60, db), info?.gainMaxDb ?? 12)]
        pts.append(p); pts.sort { $0[0] < $1[0] }
        selectedPoint = pts.firstIndex { $0 == p }
        commitLine(pts, say: L("Punkt gesetzt: \(Self.sec(p[0])), \(Self.db(p[1])).", "Point added: \(Self.sec(p[0])), \(Self.db(p[1]))."))
    }

    func movePoint(_ i: Int, t: Double? = nil, db: Double? = nil, commit: Bool) {
        var pts = points(for: layer)
        guard pts.indices.contains(i) else { return }
        let lo = i > 0 ? pts[i - 1][0] : 0, hi = i < pts.count - 1 ? pts[i + 1][0] : seconds   // Punkte überholen sich nicht
        if let t { pts[i][0] = min(max(lo, t), hi) }
        if let db { pts[i][1] = (min(max(info?.gainMinDb ?? -60, db), info?.gainMaxDb ?? 12) * 10).rounded() / 10 }
        if commit { commitLine(pts, say: L("Punkt \(i + 1): \(Self.sec(pts[i][0])), \(Self.db(pts[i][1])).", "Point \(i + 1): \(Self.sec(pts[i][0])), \(Self.db(pts[i][1])).")) }
        else { draftPoints = pts }
    }

    func deletePoint(_ i: Int) {
        var pts = points(for: layer)
        guard pts.indices.contains(i) else { return }
        pts.remove(at: i)
        selectedPoint = pts.isEmpty ? nil : min(i, pts.count - 1)
        commitLine(pts, say: L("Punkt gelöscht.", "Point deleted."))
    }

    /// Lautheit ausgleichen: Der Dienst schlägt eine Gainline für „Alles“ vor, die die Sprache gleichmäßig laut macht.
    /// Sie wird wie eine von Hand gesetzte Linie übernommen (rückgängig zu machen, Punkte frei verschiebbar).
    func levelLoudness() {
        struct Req: Encodable {
            var t0: Double?; var t1: Double?; var maxDb: Double; var windowS: Double; var targetLufs: Double?
            enum CodingKeys: String, CodingKey { case t0, t1, maxDb, windowS, targetLufs }
            func encode(to e: Encoder) throws {                       // targetLufs immer mitschicken: null = Lautheit der Stelle behalten
                var c = e.container(keyedBy: CodingKeys.self)
                try c.encodeIfPresent(t0, forKey: .t0); try c.encodeIfPresent(t1, forKey: .t1)
                try c.encode(maxDb, forKey: .maxDb); try c.encode(windowS, forKey: .windowS); try c.encode(targetLufs, forKey: .targetLufs)
            }
        }
        struct Resp: Decodable { var points: [[Double]]; var beforeLufs: Double; var afterLufs: Double; var integratedAfterLufs: Double? }
        let sel = hasSelection ? (selStart!, selEnd!) : nil, where_ = rangeText()
        let req = Req(t0: sel?.0, t1: sel?.1, maxDb: levelMaxDB, windowS: levelWindow, targetLufs: levelToTarget ? levelTarget : nil)
        layer = "alle"; selectedPoint = nil; draftPoints = nil; levelResult = nil
        stop(); loading = true
        announce(L("Lautheit wird gemessen …", "Measuring loudness …"))
        Task {
            do {
                let r: Resp = try await backend.send("POST", "/v1/jobs/\(jobID)/editor/lautheit", req)
                let integ = r.integratedAfterLufs.map { L(", integriert \(Self.lufs($0))", ", integrated \(Self.lufs($0))") } ?? ""
                levelResult = L("Sprache vorher \(Self.lufs(r.beforeLufs)), nachher \(Self.lufs(r.afterLufs))\(integ).",
                                "Speech before \(Self.lufs(r.beforeLufs)), after \(Self.lufs(r.afterLufs))\(integ).")
                commitLine(r.points, say: L("Lautheit ausgeglichen \(where_), Gainline mit \(r.points.count) Punkten. ", "Loudness levelled \(where_), gain line with \(r.points.count) points. ")
                           + (levelResult ?? "") + L(" Rückgängig mit Befehl-Z.", " Undo with Command-Z."))
            } catch {
                loading = false
                fail(APIErrorText.of(error))
            }
        }
    }

    func clearLine() {
        selectedPoint = nil
        commitLine([], say: L("Gainline von \(layerName(layer)) entfernt.", "Gain line of \(layerName(layer)) removed."))
    }

    // --- Wiedergabe ------------------------------------------------------------------------------
    /// Spielt ab Position (oder Auswahl/Anfang). Mit Schleife wiederholt es die Auswahl.
    func play(from pos: Double? = nil) {
        stop()
        let part = listenPart == "mix" ? (showResult ? "ergebnis" : "original") : listenPart
        let (a, b) = hasSelection ? (selStart!, selEnd!) : (cursor ?? 0, seconds)
        Task {
            do {
                let data: Data
                switch part {
                case "ergebnis": guard let r = result else { return }; data = r.wav
                case "original": guard let o = original else { return }; data = o.wav
                default:
                    if let d = soloCache[part] { data = d } else {
                        loading = true
                        data = try await fetch(part).wav; soloCache = [part: data]
                        loading = false
                    }
                }
                let p = try AVAudioPlayer(data: data)
                p.numberOfLoops = 0
                p.currentTime = max(0, pos ?? a)
                playRange = (a, b); player = p; playerPart = part
                guard p.play() else { throw APIError(code: "wiedergabe", message: L("Der Ton lässt sich nicht abspielen. Bitte prüfe die Tonausgabe dieses Rechners.", "The audio cannot be played. Please check this computer's audio output."), status: 0) }
                playing = true
                timer = Timer.scheduledTimer(withTimeInterval: 1 / 30, repeats: true) { [weak self] _ in Task { @MainActor in self?.tick() } }
            } catch {
                loading = false; fail(APIErrorText.of(error))
            }
        }
        if Date().timeIntervalSince(lastAlive) > 60 { lastAlive = Date(); keepAlive() }      // Abhören zählt als Arbeit
    }
    private var lastAlive = Date.distantPast

    private func tick() {
        guard let p = player else { return }
        playhead = p.currentTime
        if p.currentTime >= playRange.1 || !p.isPlaying {
            if loop && hasSelection { p.currentTime = playRange.0; if !p.isPlaying { p.play() } }
            else { stop() }
        }
    }

    func stop() {
        timer?.invalidate(); timer = nil
        player?.stop(); player = nil
        if playing { playing = false }
        playhead = nil
    }

    func togglePlay() { playing ? stop() : play() }

    /// A/B: zwischen Original und Ergebnis wechseln, an derselben Stelle weiterhören.
    func toggleAB() {
        showResult.toggle()
        announce(showResult ? L("B: Ergebnis.", "B: result.") : L("A: Original.", "A: original."))
        if playing, listenPart == "mix", let t = player?.currentTime { play(from: t) }
    }

    func listen(_ part: String) {
        listenPart = part
        announce(part == "mix" ? L("Hören: Mischung.", "Listening: mix.") : part == "differenz" ? L("Hören: was entfernt wurde.", "Listening: what was removed.")
                 : L("Hören: Ebene \(layerName(String(part.dropFirst(6)))) allein.", "Listening: layer \(layerName(String(part.dropFirst(6)))) solo."))
        if playing { play(from: player?.currentTime) }
    }

    // --- Ansicht ----------------------------------------------------------------------------------
    func zoom(_ factor: Double, around c: Double? = nil) {
        let mid = c ?? (viewStart + viewEnd) / 2, span = min(seconds, max(0.05, (viewEnd - viewStart) * factor))
        viewStart = max(0, min(seconds - span, mid - span / 2)); viewEnd = viewStart + span
    }

    func zoomToSelection() {
        guard hasSelection else { viewStart = 0; viewEnd = seconds; return }
        let pad = (selEnd! - selStart!) * 0.1
        viewStart = max(0, selStart! - pad); viewEnd = min(seconds, selEnd! + pad)
    }

    func scroll(_ by: Double) {
        let span = viewEnd - viewStart
        viewStart = max(0, min(seconds - span, viewStart + by * span)); viewEnd = viewStart + span
    }

    func selectAll() { selStart = 0; selEnd = seconds; selLow = nil; selHigh = nil }
    func clearSelection() { selStart = nil; selEnd = nil; selLow = nil; selHigh = nil }
    func selectMarked() {
        guard let s = info?.selectionS, s.count == 2 else { return }
        selStart = s[0]; selEnd = s[1]; selLow = nil; selHigh = nil
    }

    static func sec(_ s: Double) -> String { L(String(format: "%.2f s", s).replacingOccurrences(of: ".", with: ","), String(format: "%.2f s", s)) }
    static func db(_ d: Double) -> String {
        if d <= -60 { return L("stumm", "muted") }
        let s = (d > 0 ? "+" : "") + String(format: "%.1f dB", d)
        return L(s.replacingOccurrences(of: ".", with: ","), s)
    }
    static func lufs(_ v: Double) -> String { L(String(format: "%.1f LUFS", v).replacingOccurrences(of: ".", with: ",").replacingOccurrences(of: "-", with: "−"), String(format: "%.1f LUFS", v).replacingOccurrences(of: "-", with: "−")) }
    static func sec1(_ s: Double) -> String { L(String(format: "%.1f s", s).replacingOccurrences(of: ".", with: ","), String(format: "%.1f s", s)) }
    static func hz(_ f: Double) -> String { f >= 1000 ? L(String(format: "%.1f kHz", f / 1000).replacingOccurrences(of: ".", with: ","), String(format: "%.1f kHz", f / 1000)) : "\(Int(f)) Hz" }
}
