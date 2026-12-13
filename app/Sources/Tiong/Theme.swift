import AppKit
import SwiftUI

/// Drei Darstellungen. Keine Information steckt nur in der Farbe: Jeder Zustand hat zusätzlich ein eigenes
/// Symbol (Form) und einen Text. „system“ wählt nach den macOS-Einstellungen für Kontrast und Farbunterscheidung.
/// Die Kontraste aller Farbpaare rechnet backend/tests/test_kontraste.py nach (WCAG 2.1 AA).
struct Theme: Equatable {
    var name: String
    var background: Color, card: Color, text: Color, secondary: Color, accent: Color, onAccent: Color
    var ok: Color, warning: Color, error: Color
    var border: Color, fieldBorder: Color, borderWidth: CGFloat
    var info: Color { secondary }

    /// Eine Farbe für die helle und eine für die dunkle Darstellung des Systems.
    static func dyn(_ light: (Double, Double, Double), _ dark: (Double, Double, Double)) -> Color {
        Color(nsColor: NSColor(name: nil) { a in
            let c = a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
            return NSColor(srgbRed: c.0, green: c.1, blue: c.2, alpha: 1)
        })
    }
    private static let window = Color(nsColor: .windowBackgroundColor), control = Color(nsColor: .controlBackgroundColor), label = Color(nsColor: .labelColor)
    private static let grey = dyn((0.35, 0.35, 0.35), (0.72, 0.72, 0.72))            // Erklärtexte
    private static let field = dyn((0.46, 0.46, 0.46), (0.56, 0.56, 0.56))           // Rand von Eingabefeldern

    static let standard = Theme(
        name: "standard", background: window, card: control, text: label, secondary: grey,
        accent: dyn((0.78, 0.42, 0.0), (0.86, 0.47, 0.0)), onAccent: dyn((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        ok: dyn((0.13, 0.55, 0.27), (0.25, 0.70, 0.40)), warning: dyn((0.72, 0.40, 0.0), (0.90, 0.55, 0.10)), error: dyn((0.78, 0.15, 0.12), (1.0, 0.42, 0.38)),
        border: Color(nsColor: .separatorColor), fieldBorder: field, borderWidth: 1)

    /// Für Rot-Grün-Sehschwäche: Blau, Orange und Magenta statt Grün, Gelb und Rot (angelehnt an die Okabe-Ito-Palette).
    static let rotGruen = Theme(
        name: "rot_gruen", background: window, card: control, text: label, secondary: grey,
        accent: dyn((0.0, 0.45, 0.70), (0.35, 0.70, 0.95)), onAccent: dyn((1.0, 1.0, 1.0), (0.0, 0.0, 0.0)),
        ok: dyn((0.0, 0.45, 0.70), (0.35, 0.70, 0.95)), warning: dyn((0.70, 0.42, 0.0), (0.90, 0.62, 0.0)), error: dyn((0.66, 0.28, 0.50), (0.90, 0.60, 0.78)),
        border: Color(nsColor: .separatorColor), fieldBorder: field, borderWidth: 1)

    /// Hoher Kontrast: Schwarz, Weiß, Gelb; kräftige Ränder, keine Transparenz.
    static let hoherKontrast = Theme(
        name: "hoher_kontrast", background: .black, card: .black, text: .white, secondary: .white,
        accent: Color(red: 1.0, green: 0.85, blue: 0.0), onAccent: .black,
        ok: .white, warning: Color(red: 1.0, green: 0.85, blue: 0.0), error: Color(red: 1.0, green: 0.55, blue: 0.55),
        border: .white, fieldBorder: .white, borderWidth: 2)

    static func resolve(_ choice: String, increasedContrast: Bool, withoutColor: Bool) -> Theme {
        switch choice {
        case "standard": return .standard
        case "rot_gruen": return .rotGruen
        case "hoher_kontrast": return .hoherKontrast
        default: return increasedContrast ? .hoherKontrast : (withoutColor ? .rotGruen : .standard)
        }
    }

    func color(_ severity: String) -> Color {
        switch severity { case "ok": return ok; case "warnung": return warning; case "fehler": return error; default: return info }
    }
    static func symbol(_ severity: String) -> String {
        switch severity {
        case "ok": return "checkmark.circle.fill"
        case "warnung": return "exclamationmark.triangle.fill"
        case "fehler": return "xmark.octagon.fill"
        default: return "info.circle.fill"
        }
    }
    static func word(_ severity: String) -> String {
        switch severity {
        case "ok": return L("In Ordnung", "OK"); case "warnung": return L("Hinweis", "Note")
        case "fehler": return L("Fehler", "Error"); default: return L("Information", "Information")
        }
    }
}

private struct ThemeKey: EnvironmentKey { static let defaultValue = Theme.standard }
private struct FontScaleKey: EnvironmentKey { static let defaultValue: Double = 1.0 }
extension EnvironmentValues {
    var theme: Theme { get { self[ThemeKey.self] } set { self[ThemeKey.self] = newValue } }
    /// Schriftgröße der App (1,0 bis 2,0). macOS kennt keine systemweite Textgröße für Programme, deshalb eine eigene.
    var fontScale: Double { get { self[FontScaleKey.self] } set { self[FontScaleKey.self] = newValue } }
}

extension Font {
    static func plex(_ style: Font.TextStyle, _ weight: Font.Weight = .regular, scale: Double) -> Font {
        let size: CGFloat
        switch style {
        case .largeTitle: size = 26; case .title: size = 22; case .title2: size = 18; case .title3: size = 16
        case .headline: size = 14; case .subheadline: size = 13; case .caption, .caption2, .footnote: size = 12
        default: size = 14
        }
        return .custom("IBM Plex Sans", fixedSize: size * scale).weight(weight)
    }
}

private struct PlexFont: ViewModifier {
    @Environment(\.fontScale) var scale
    var style: Font.TextStyle, weight: Font.Weight
    func body(content: Content) -> some View { content.font(.plex(style, weight, scale: scale)) }
}
extension View {
    /// IBM Plex Sans in der eingestellten Schriftgröße.
    func plexFont(_ style: Font.TextStyle, _ weight: Font.Weight = .regular) -> some View { modifier(PlexFont(style: style, weight: weight)) }
}

/// Zustand mit Symbol, Farbe und Text – nie Farbe allein. Bei Fehlern und Hinweisen steht das Wort sichtbar davor.
struct StateLabel: View {
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    var severity: String, text: String
    var body: some View {
        let word = severity == "fehler" || severity == "warnung" ? Theme.word(severity) + ": " : ""
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: Theme.symbol(severity)).font(.system(size: 13 * scale)).foregroundColor(theme.color(severity)).accessibilityHidden(true)
            (Text(word).font(.plex(.subheadline, .semibold, scale: scale)) + Text(text).font(.plex(.subheadline, scale: scale)))
                .foregroundColor(theme.text).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(Theme.word(severity)): \(text)")
        .accessibilityAddTraits(.isStaticText)
    }
}

/// Gewöhnlicher Knopf, dessen Beschriftung mit der eingestellten Schriftgröße wächst.
struct TButton: View {
    var title: String
    var action: () -> Void
    init(_ title: String, action: @escaping () -> Void) { self.title = title; self.action = action }
    var body: some View { Button(action: action) { Text(title).plexFont(.body) } }
}

struct Card<Content: View>: View {
    @Environment(\.theme) var theme
    var title: String
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).plexFont(.headline, .semibold).foregroundColor(theme.text).accessibilityAddTraits(.isHeader)
            content
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(theme.card)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(theme.border, lineWidth: theme.borderWidth))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

struct PrimaryButton: ButtonStyle {
    @Environment(\.theme) var theme
    @Environment(\.isEnabled) var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.plexFont(.headline, .semibold)
            .padding(.horizontal, 18).padding(.vertical, 9)
            .foregroundColor(enabled ? theme.onAccent : theme.secondary)
            .background(enabled ? theme.accent.opacity(configuration.isPressed ? 0.8 : 1) : theme.card)
            // Nicht bedienbar: gestrichelter Rand, damit der Knopf auch ohne Farbe nicht wie ein bedienbarer aussieht.
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(enabled ? theme.accent : theme.fieldBorder,
                                                              style: StrokeStyle(lineWidth: max(theme.borderWidth, 1), dash: enabled ? [] : [4, 3])))
            .clipShape(RoundedRectangle(cornerRadius: 7))
    }
}
