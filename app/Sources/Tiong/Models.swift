import Foundation

// Nur die Felder, die die Oberfläche wirklich liest. Was der Dienst sonst noch schickt, wird ignoriert;
// so bricht die App nicht, wenn dort ein Feld dazukommt oder wegfällt.

struct ErrorInfo: Codable, Equatable { var code: String; var message: String }
struct ErrorEnvelope: Codable { var error: ErrorInfo }
struct APIError: LocalizedError { var code: String; var message: String; var status: Int
    var errorDescription: String? { message } }

struct StateInfo: Codable, Equatable { var code: String; var severity: String; var stateText: String }
struct McpBrief: Codable, Equatable { var enabled: Bool; var stateText: String; var severity: String }
/// Stimme freistellen: ob eine Referenzstimme gemerkt ist (nur ihr Stimmabdruck, im Speicher des Dienstes).
struct ReferenceInfo: Codable, Equatable { var present: Bool; var seconds: Double?; var remainingS: Double? }
struct Engines: Codable, Equatable { var freistellen: Bool?; var editor: Bool? }
struct Status: Codable, Equatable { var protools: StateInfo; var network: StateInfo; var mcp: McpBrief; var job: Job?
    var reference: ReferenceInfo?; var engines: Engines? }

struct PTContext: Codable, Equatable { var sessionName: String; var trackName: String; var channels: Int; var seconds: Double; var candidates: [String]? }
struct Voice: Codable, Equatable, Identifiable { var id: String; var name: String; var description: String; var preview: String; var favorite: Bool? }
struct Favorites: Codable { var voices: [String] }
struct Voices: Codable { var voices: [Voice] }
struct ModeInfo: Codable, Equatable { var timing: String?; var schuetzt: [String]; var schuetztNicht: [String] }
struct Modes: Codable, Equatable { var a: ModeInfo; var b: ModeInfo; var f: ModeInfo? }
/// Eine erkannte Stimme in der markierten Stelle, mit Hörprobe.
struct SpeakerInfo: Codable, Equatable, Identifiable { var index: Int; var seconds: Double; var preview: String
    var id: Int { index } }
struct ExtractInfo: Codable, Equatable { var output: String; var gainDb: Double; var speaker: String }

struct JobWarning: Codable, Equatable, Identifiable { var code: String; var severity: String; var text: String
    var id: String { code + text } }
struct JobResult: Codable, Equatable { var verified: Bool? }
struct Job: Codable, Equatable {
    var id: String; var state: String; var stateText: String
    var progress: Double; var step: Int?; var steps: Int; var elapsedS: Double; var summary: String; var active: Bool
    var warnings: [JobWarning]; var error: ErrorInfo?; var result: JobResult?
    var canCancel: Bool; var needsApproval: Bool; var approvalRemainingS: Double?
    var mode: String; var voice: Voice?; var protection: ModeInfo?
    var needsSpeaker: Bool?; var speakers: [SpeakerInfo]?; var choiceRemainingS: Double?; var extract: ExtractInfo?
    /// Auftrag der Funktion „Stimme freistellen“ (f) oder ihr Hilfsschritt „Referenz merken“ (r).
    var isExtract: Bool { mode == "f" || mode == "r" }
    /// Reiter, zu dem der Auftrag gehört.
    var function: String { mode == "e" ? "editor" : isExtract ? "freistellen" : "verfremden" }
}

struct Segment: Codable, Equatable, Identifiable { var index: Int; var sessionStartS: Double; var text: String
    var id: Int { index } }
struct Transcript: Codable { var segments: [Segment] }

struct Dialog: Codable, Equatable { var text: String; var title: String; var confirmLabel: String; var cancelLabel: String }
struct McpSettings: Codable, Equatable {
    var enabled: Bool; var level: String; var stateText: String; var severity: String; var warning: Dialog; var contentWarning: Dialog
}
struct AppearanceChoice: Codable, Equatable, Identifiable { var id: String; var name: String; var description: String }
struct AppearanceSettings: Codable, Equatable { var appearance: String; var choices: [AppearanceChoice]? }
struct Pronunciation: Codable, Equatable { var entries: [String: String] }
struct SpeechSettings: Codable, Equatable { var lebendigkeit: Double; var ausdruck: Double; static let standard = SpeechSettings(lebendigkeit: 0.5, ausdruck: 0.5) }
struct HandleSettings: Codable, Equatable { var seconds: Double }
struct Document: Codable, Equatable { var id: String; var title: String; var markdown: String }
struct APIErrorText { static func of(_ e: Error) -> String { (e as? APIError)?.message ?? L("Das hat nicht geklappt. Bitte versuche es erneut.", "That did not work. Please try again.") } }

struct Launch: Codable { var python: String; var backendDir: String; var env: [String: String]? }
struct Endpoint: Codable { var port: Int; var pid: Int32 }
