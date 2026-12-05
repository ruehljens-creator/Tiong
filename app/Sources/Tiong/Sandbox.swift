import Foundation

/// Netzsperre der Oberfläche: Auch das Fenster läuft in einer macOS-Sandbox, die nur Verbindungen zum eigenen
/// Rechner erlaubt – und dort nur zur lokalen API und zu Pro Tools. Das Profil ist dieselbe Datei wie beim Dienst
/// (backend/tiong/loopback.sb, als Kopie im Programmpaket). Erzwungen wird es vom Kernel. Ob es gilt, probiert
/// die App aus, statt sich auf eine Auskunft zu verlassen.
enum Sandbox {
    static let exec = "/usr/bin/sandbox-exec"

    /// Port der lokalen API. Die App legt ihn fest, bevor die Sperre gilt, weil die Sperre nur diesen Port erlaubt.
    static var apiPort: Int { Int(ProcessInfo.processInfo.environment["TIONG_PORT"] ?? "") ?? 0 }

    /// Läuft der Prozess in irgendeiner Sandbox? (Auskunft des Kernels.)
    static var inSandbox: Bool {
        typealias Check = @convention(c) (pid_t, UnsafePointer<CChar>?, Int32) -> Int32
        guard let sym = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "sandbox_check") else { return false }
        return unsafeBitCast(sym, to: Check.self)(getpid(), nil, 0) == 1
    }

    /// Ein „connect“ muss am Kernel scheitern (EPERM). UDP-connect sendet kein Paket; 192.0.2.1 ist eine Dokumentationsadresse.
    private static func refused(_ family: Int32, _ type: Int32, _ host: String, _ port: UInt16) -> Bool {
        let fd = socket(family, type, 0)
        guard fd >= 0 else { return errno == EPERM }
        defer { close(fd) }
        var r: Int32 = 0
        if family == AF_INET {
            var a = sockaddr_in()
            a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size); a.sin_family = sa_family_t(AF_INET); a.sin_port = port.bigEndian
            inet_pton(AF_INET, host, &a.sin_addr)
            r = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } }
        } else {
            var a = sockaddr_in6()
            a.sin6_len = UInt8(MemoryLayout<sockaddr_in6>.size); a.sin6_family = sa_family_t(AF_INET6); a.sin6_port = port.bigEndian
            inet_pton(AF_INET6, host, &a.sin6_addr)
            r = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in6>.size)) } }
        }
        return r != 0 && errno == EPERM
    }

    /// Ein Port im Netz darf sich nicht öffnen lassen: „bind“ auf alle Schnittstellen muss am Kernel scheitern.
    private static var listenRefused: Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return errno == EPERM }
        defer { close(fd) }
        var a = sockaddr_in()
        a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size); a.sin_family = sa_family_t(AF_INET); a.sin_port = 0; a.sin_addr.s_addr = 0
        let r = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } }
        return r != 0 && errno == EPERM
    }

    /// Einmal beim Start ausprobiert: nach außen nichts, kein UDP, kein IPv6 – auch nicht zum eigenen Rechner.
    static let active: Bool = inSandbox && apiPort > 0
        && refused(AF_INET, SOCK_DGRAM, "192.0.2.1", 9) && refused(AF_INET, SOCK_DGRAM, "127.0.0.1", 9)
        && refused(AF_INET6, SOCK_STREAM, "::1", 9) && refused(AF_INET6, SOCK_DGRAM, "::1", 9) && listenRefused

    private static func freePort() -> Int {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return 0 }
        defer { close(fd) }
        var a = sockaddr_in()
        a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size); a.sin_family = sa_family_t(AF_INET); a.sin_port = 0
        inet_pton(AF_INET, "127.0.0.1", &a.sin_addr)
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let ok = withUnsafeMutablePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, len) == 0 && getsockname(fd, $0, &len) == 0 } }
        return ok ? Int(UInt16(bigEndian: a.sin_port)) : 0
    }

    /// Startet das Programm in der Sandbox neu. Kehrt nur zurück, wenn es schon in einer läuft oder das nicht geht.
    static func enter() {
        var core = rlimit(rlim_cur: 0, rlim_max: 0)
        setrlimit(RLIMIT_CORE, &core)                    // kein Speicherabbild mit Wortlaut auf der Platte
        guard !inSandbox, FileManager.default.isExecutableFile(atPath: exec), let me = Bundle.main.executablePath,
              let profile = Bundle.main.url(forResource: "loopback", withExtension: "sb")?.path else { return }
        let port = freePort()
        guard port > 0 else { return }
        setenv("TIONG_PORT", String(port), 1)             // der Dienst erbt Sperre und Port
        let home = URL(fileURLWithPath: NSHomeDirectory()).resolvingSymlinksInPath().path
        let args = [exec, "-D", "HOME=\(home)", "-D", "API_PORT=\(port)", "-f", profile, me] + CommandLine.arguments.dropFirst()
        var argv: [UnsafeMutablePointer<CChar>?] = args.map { strdup($0) } + [nil]
        execv(exec, &argv)
    }
}
