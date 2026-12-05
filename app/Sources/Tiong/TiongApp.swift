import AppKit
import CoreText
import SwiftUI

@main
enum Main {
    static func main() {
        Sandbox.enter()                                    // kehrt nur zurück, wenn die Netzsperre gilt (oder nicht möglich ist)
        // Keine Systemdienste, die Text aus dem Fenster an andere Programme reichen: Diktat und Zeichenübersicht aus dem Menü.
        UserDefaults.standard.set(true, forKey: "NSDisabledDictationMenuItem")
        UserDefaults.standard.set(true, forKey: "NSDisabledCharacterPaletteMenuItem")
        TiongApp.main()
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var onQuit: (() -> Void)?
    var busy: (() -> Bool)?
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { onQuit?() }
    private var tidying = false
    func applicationDidFinishLaunching(_ notification: Notification) {
        // SwiftUI baut die Menüs immer wieder neu auf; deshalb wird nach jedem Einfügen eines Eintrags aufgeräumt.
        NotificationCenter.default.addObserver(forName: NSMenu.didAddItemNotification, object: nil, queue: .main) { [weak self] _ in
            guard let self, !self.tidying else { return }
            self.tidying = true
            DispatchQueue.main.async { self.removeServices(); self.tidying = false }
        }
        removeServices()
    }
    func applicationDidBecomeActive(_ notification: Notification) { removeServices() }

    /// Das Dienste-Menü reicht markierten Text an andere Programme weiter. Die laufen außerhalb der Netzsperre.
    private func removeServices() {
        let services = NSApp.servicesMenu
        if let menu = NSApp.mainMenu?.items.first?.submenu {          // am Menü selbst erkannt, nicht am Titel (Systemsprache)
            for item in menu.items where (services != nil && item.submenu === services) || item.title == "Dienste" || item.title == "Services" { menu.removeItem(item) }
        }
        if services != nil { NSApp.servicesMenu = nil }
        for top in NSApp.mainMenu?.items ?? [] {                       // Kennwörter und Kontakte gehören nicht in ein Transkript
            for item in top.submenu?.items ?? [] where item.title == "Automatisch ausfüllen" || item.title == "AutoFill" { top.submenu?.removeItem(item) }
        }
    }

    /// Mit laufendem Auftrag fragt Tiong nach. Vorauswahl ist „Weiterarbeiten“.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard busy?() == true else { return .terminateNow }
        let a = NSAlert()
        a.messageText = "Es läuft noch eine Verarbeitung"
        a.informativeText = "Wenn du Tiong jetzt beendest, wird die Verarbeitung abgebrochen und ein Transkript verworfen. Wird das Ergebnis gerade eingesetzt, wartet Tiong diesen Schritt noch ab."
        a.addButton(withTitle: "Weiterarbeiten")
        a.addButton(withTitle: "Verarbeitung abbrechen und beenden")
        return a.runModal() == .alertFirstButtonReturn ? .terminateCancel : .terminateNow
    }
}

struct TiongApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var model = AppModel()

    init() {
        if let dir = Bundle.main.resourceURL?.appendingPathComponent("Fonts"),
           let fonts = try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil) {
            for f in fonts where f.pathExtension == "otf" { CTFontManagerRegisterFontsForURL(f as CFURL, .process, nil) }
        }
    }

    var body: some Scene {
        WindowGroup("Tiong") {
            Root().environmentObject(model).onAppear {
                delegate.onQuit = { model.shutdown() }; delegate.busy = { model.busy }
                model.boot()
            }
        }
        .defaultSize(width: 580, height: 780)
        .commands { TiongCommands(model: model) }
    }
}

/// Alle Befehle stehen auch in der Menüleiste – dort findet sie, wer per Tastatur oder Sprache bedient.
struct TiongCommands: Commands {
    @ObservedObject var model: AppModel
    var body: some Commands {
        CommandGroup(replacing: .newItem) {}
        CommandGroup(replacing: .appSettings) {
            Button("Einstellungen …") { model.openSettings() }.keyboardShortcut(",", modifiers: .command)
        }
        CommandMenu("Auftrag") {
            Button("Verfremden") { model.startJob() }.keyboardShortcut(.return, modifiers: .command).disabled(!model.canStart)
            Button("Freigeben und neu sprechen") { model.approve() }.keyboardShortcut(.return, modifiers: [.command, .shift])
                .disabled(model.job?.needsApproval != true || model.segments.isEmpty || model.showSettings)
            Button("Frist verlängern") { model.extendApproval() }.keyboardShortcut("f", modifiers: [.command, .shift])
                .disabled(model.job?.needsApproval != true || model.segments.isEmpty)
            Button("Abbrechen") { model.cancelJob() }.keyboardShortcut(".", modifiers: .command).disabled(model.job?.canCancel != true)
            Divider()
            Button(model.previewing || model.previewLoading ? "Hörprobe anhalten" : "Ersatzstimme vorhören") { model.togglePreview() }
                .keyboardShortcut("p", modifiers: .command).disabled(model.busy || !model.voiceKnown || model.showSettings)
            Divider()
            // Solange die Einstellungen offen sind, ändert kein Befehl etwas dahinter.
            Button("Weg A: Stimme umwandeln") { model.chooseMode("a") }.keyboardShortcut("1", modifiers: .command).disabled(model.busy || model.showSettings)
            Button("Weg B: Transkript neu sprechen") { model.chooseMode("b") }.keyboardShortcut("2", modifiers: .command).disabled(model.busy || model.showSettings)
        }
        // Im Menü „Darstellung“ des Systems, nicht in einem zweiten gleichen Namens.
        CommandGroup(after: .toolbar) {
            Button("Schrift größer") { model.changeFont(1) }.keyboardShortcut("+", modifiers: .command).disabled(model.fontScale >= 2.0)
            Button("Schrift kleiner") { model.changeFont(-1) }.keyboardShortcut("-", modifiers: .command).disabled(model.fontScale <= 1.0)
            Button("Normale Schriftgröße") { model.changeFont(0) }.keyboardShortcut("0", modifiers: .command)
            Divider()
        }
        CommandGroup(replacing: .help) {
            Button("Tiong-Handbuch") { model.openSettings("handbuch") }
            Button("Lizenzen") { model.openSettings("lizenzen") }
            Divider()
            Button("Debugprotokoll im Finder zeigen") {
                let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Tiong")
                let file = dir.appendingPathComponent("debug.log")
                if FileManager.default.fileExists(atPath: file.path) { NSWorkspace.shared.activateFileViewerSelecting([file]) }
                else { NSWorkspace.shared.open(dir) }
            }
            .accessibilityHint("Zeigt das Protokoll der letzten Stunde. Es enthält Zeiten und Schritte, keinen Wortlaut und keine Spurnamen.")
        }
    }
}

struct Root: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.colorSchemeContrast) var contrast
    @Environment(\.accessibilityDifferentiateWithoutColor) var withoutColor

    var body: some View {
        let theme = Theme.resolve(model.appearance, increasedContrast: contrast == .increased, withoutColor: withoutColor)
        Group {
            if Sandbox.active {
                MainView()
            } else {
                Card(title: "Tiong startet nicht") {
                    StateLabel(severity: "fehler", text: "Die Netzsperre des Systems lässt sich nicht einschalten. Zum Schutz der Quellen arbeitet Tiong so nicht. Bitte wende dich an die Technik.")
                }.padding(18).frame(maxHeight: .infinity, alignment: .top).background(theme.background)
            }
        }
        .environment(\.theme, theme)
        .environment(\.fontScale, model.fontScale)
        .environment(\.openURL, OpenURLAction { _ in .discarded })      // Tiong öffnet nichts in anderen Programmen
        .preferredColorScheme(theme.name == "hoher_kontrast" ? .dark : nil)
        .frame(minWidth: 500, minHeight: 520)
    }
}
