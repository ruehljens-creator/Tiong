import Foundation

/// Sprache der Oberfläche. Gespeichert unter „sprache“; ohne Eintrag folgt sie der Systemsprache (Deutsch oder sonst Englisch).
enum UISprache: String, CaseIterable {
    case de, en

    static var current: UISprache {
        if let s = UserDefaults.standard.string(forKey: "sprache"), let v = UISprache(rawValue: s) { return v }
        return (Locale.preferredLanguages.first ?? "").lowercased().hasPrefix("de") ? .de : .en
    }

    /// Name der Sprache in ihr selbst – so findet sie jeder, egal welche Sprache gerade gilt.
    var ownName: String { self == .de ? "Deutsch" : "English" }
}

/// Deutscher oder englischer Text, je nach eingestellter Sprache der Oberfläche.
func L(_ de: String, _ en: String) -> String { UISprache.current == .de ? de : en }
