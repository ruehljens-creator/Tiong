import Foundation

/// Startet den lokalen Dienst und spricht mit ihm. Die Oberfläche enthält keine Fachlogik: Alles läuft über die API.
final class Backend {
    static let support = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Tiong")
    private var process: Process?
    private let base = URL(string: "http://127.0.0.1:\(Sandbox.apiPort)")!      // den Port legt die App fest (Sandbox.swift)
    private var token = ""
    private let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral          // kein Cache, keine Cookies auf der Platte
        c.connectionProxyDictionary = [:]                   // nie über einen Proxy
        c.timeoutIntervalForRequest = 20
        c.waitsForConnectivity = false
        return URLSession(configuration: c)
    }()
    private let decoder: JSONDecoder = { let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d }()
    private let encoder: JSONEncoder = { let e = JSONEncoder(); e.keyEncodingStrategy = .convertToSnakeCase; return e }()

    /// Läuft der Dienstprozess noch, den diese App gestartet hat?
    var alive: Bool { process?.isRunning == true }

    /// Das Token gehört nur dann zu unserem Dienst, wenn dessen Prozess und Port in der Endpunkt-Datei stehen.
    private func readToken(pid: Int32) -> Bool {
        guard let d = try? Data(contentsOf: Self.support.appendingPathComponent("api-endpoint")),
              let ep = try? decoder.decode(Endpoint.self, from: d), ep.pid == pid, ep.port == Sandbox.apiPort,
              let t = try? String(contentsOf: Self.support.appendingPathComponent("api-token"), encoding: .utf8), t.count >= 16
        else { return false }
        token = t
        return true
    }

    /// Eigenständige App aus dem DMG: Python, Dienst, Spracherkennung, Modelle und Stimmen liegen in Contents/Resources/runtime.
    static func bundledLaunch() -> Launch? {
        guard let rt = Bundle.main.resourceURL?.appendingPathComponent("runtime"),
              FileManager.default.fileExists(atPath: rt.appendingPathComponent("python/bin/python3.11").path) else { return nil }
        return Launch(python: rt.appendingPathComponent("python/bin/python3.11").path, backendDir: rt.appendingPathComponent("backend").path,
                      env: ["TIONG_WHISPER_BIN": rt.appendingPathComponent("whisper/whisper-cli").path,
                            "TIONG_MODELS_DIR": rt.appendingPathComponent("models").path,
                            "TIONG_VOICES_DIR": rt.appendingPathComponent("voices").path,
                            "PYTHONDONTWRITEBYTECODE": "1",          // das signierte Paket bleibt unverändert
                            "PYTHONNOUSERSITE": "1"])
    }

    /// Entwicklung: launch.json im Tiong-Ordner (tools/dev-setup.sh).
    static func devLaunch(_ decoder: JSONDecoder) -> Launch? {
        guard let d = try? Data(contentsOf: support.appendingPathComponent("launch.json")) else { return nil }
        return try? decoder.decode(Launch.self, from: d)
    }

    /// Startet den Dienst und wartet, bis er antwortet.
    func start() async throws {
        stop()
        guard let launch = Self.bundledLaunch() ?? Self.devLaunch(decoder), FileManager.default.isExecutableFile(atPath: launch.python)
        else { throw APIError(code: "nicht_installiert", message: "Tiong ist nicht vollständig installiert: Der Dienst wurde nicht gefunden. Bitte installiere Tiong neu.", status: 0) }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: launch.python)
        p.arguments = ["-m", "tiong.daemon"]
        p.currentDirectoryURL = URL(fileURLWithPath: launch.backendDir)
        var env = ProcessInfo.processInfo.environment.filter { !$0.key.lowercased().contains("proxy") }
        env.merge(launch.env ?? [:]) { $1 }
        env["TIONG_PARENT_PID"] = String(getpid())           // der Dienst endet, wenn die App verschwindet
        env["TIONG_PORT"] = String(Sandbox.apiPort)
        env["PYTHONPATH"] = launch.backendDir
        p.environment = env
        p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        try p.run()
        process = p
        for _ in 0..<600 {      // bis zu zwei Minuten, solange der Dienstprozess lebt
            try await Task.sleep(nanoseconds: 200_000_000)
            if readToken(pid: p.processIdentifier), (try? await get("/v1/status") as Status) != nil { return }
            if !p.isRunning { break }
        }
        let code = p.isRunning ? 0 : p.terminationStatus
        stop()
        if code == 3 { throw APIError(code: "dienst_laeuft_schon", message: "Es läuft bereits ein Tiong-Dienst, vermutlich aus einem zweiten Tiong-Fenster oder einem anderen Benutzerkonto. Bitte beende das andere Tiong und versuche es erneut.", status: 0) }
        if code == 4 { throw APIError(code: "netzsperre_fehlt", message: "Die Netzsperre des Systems lässt sich für den Tiong-Dienst nicht einschalten. Zum Schutz der Quellen arbeitet Tiong so nicht. Bitte wende dich an die Technik.", status: 0) }
        throw APIError(code: "dienst_startet_nicht", message: "Der Tiong-Dienst startet nicht. Bitte starte Tiong neu. Bleibt der Fehler, wende dich an die Technik; Einzelheiten stehen im Protokoll im Ordner Library/Logs/Tiong.", status: 0)
    }

    func stop() {
        if let p = process, p.isRunning { p.terminate() }    // SIGTERM: der Dienst räumt auf und löscht Token und Temp-Ordner
        process = nil
    }

    private func request(_ method: String, _ path: String, body: Data? = nil) async throws -> Data {
        var r = URLRequest(url: base.appendingPathComponent(path))
        r.httpMethod = method
        r.setValue(token, forHTTPHeaderField: "X-Tiong-Token")
        if let body { r.httpBody = body; r.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        let data: Data, resp: URLResponse
        do { (data, resp) = try await session.data(for: r) }
        catch { throw APIError(code: "dienst_antwortet_nicht", message: "Der Tiong-Dienst antwortet gerade nicht. Bitte versuche es gleich noch einmal.", status: 0) }
        let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
        if !(200..<300).contains(code) {
            if let e = try? decoder.decode(ErrorEnvelope.self, from: data) { throw APIError(code: e.error.code, message: e.error.message, status: code) }
            throw APIError(code: "unbekannt", message: "Der Tiong-Dienst hat unerwartet geantwortet. Bitte versuche es erneut.", status: code)
        }
        return data
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        do { return try decoder.decode(T.self, from: data) }
        catch { throw APIError(code: "antwort_unlesbar", message: "Tiong-Fenster und Tiong-Dienst passen nicht zusammen. Bitte installiere Tiong neu.", status: 0) }
    }

    func data(_ path: String) async throws -> Data { try await request("GET", path) }
    func get<T: Decodable>(_ path: String) async throws -> T { try decode(try await request("GET", path)) }
    func send<T: Decodable, B: Encodable>(_ method: String, _ path: String, _ body: B) async throws -> T {
        try decode(try await request(method, path, body: try encoder.encode(body)))
    }
}
