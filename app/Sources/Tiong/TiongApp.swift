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
        a.messageText = L("Es läuft noch eine Verarbeitung", "Processing is still running")
        a.informativeText = L("Wenn du Tiong jetzt beendest, wird die Verarbeitung abgebrochen und ein Transkript verworfen. Wird das Ergebnis gerade eingesetzt, wartet Tiong diesen Schritt noch ab.",
                              "If you quit Tiong now, processing will be canceled and any transcript discarded. If the result is being inserted, Tiong waits for that step to finish.")
        a.addButton(withTitle: L("Weiterarbeiten", "Keep Working"))
        a.addButton(withTitle: L("Verarbeitung abbrechen und beenden", "Cancel Processing and Quit"))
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

        // Expertenmodus: eigenes Fenster für die Bearbeitung einer Stelle.
        Window(L("Tiong Editor", "Tiong Editor"), id: "editor") {
            EditorWindow().environmentObject(model)
        }
        .defaultSize(width: 1200, height: 860)
    }
}

/// Alle Befehle stehen auch in der Menüleiste – dort findet sie, wer per Tastatur oder Sprache bedient.
struct TiongCommands: Commands {
    @ObservedObject var model: AppModel
    var body: some Commands {
        CommandGroup(replacing: .newItem) {}
        CommandGroup(replacing: .appSettings) {
            Button(L("Einstellungen …", "Settings …")) { model.openSettings() }.keyboardShortcut(",", modifiers: .command)
        }
        CommandMenu(L("Auftrag", "Job")) {
            // Befehl-Eingabe startet, was der offene Reiter anbietet.
            if model.function == "editor" {
                Button(L("Markierte Stelle im Editor öffnen", "Open Selection in Editor")) { model.startEditor() }.keyboardShortcut(.return, modifiers: .command).disabled(!model.canEdit)
            } else if model.function == "freistellen" {
                Button(L("Stimme freistellen", "Isolate Voice")) { model.startExtract() }.keyboardShortcut(.return, modifiers: .command).disabled(!model.canExtract)
            } else {
                Button(L("Verfremden", "Disguise")) { model.startJob() }.keyboardShortcut(.return, modifiers: .command).disabled(!model.canStart)
            }
            Button(L("Markierte Stelle als Referenz merken", "Remember Selection as Reference")) { model.rememberReference() }.keyboardShortcut("r", modifiers: .command)
                .disabled(model.function != "freistellen" || !model.canRemember)
            Button(L("Freigeben und neu sprechen", "Approve and Re-speak")) { model.approve() }.keyboardShortcut(.return, modifiers: [.command, .shift])
                .disabled(model.job?.needsApproval != true || model.segments.isEmpty || model.showSettings)
            Button(L("Frist verlängern", "Extend Time Limit")) { model.extendApproval() }.keyboardShortcut("f", modifiers: [.command, .shift])
                .disabled(model.job?.needsApproval != true || model.segments.isEmpty)
            Button(L("Abbrechen", "Cancel")) { model.cancelJob() }.keyboardShortcut(".", modifiers: .command).disabled(model.job?.canCancel != true)
            Divider()
            Button(model.previewing || model.previewLoading ? L("Hörprobe anhalten", "Stop Preview") : L("Ersatzstimme vorhören", "Preview Replacement Voice")) { model.togglePreview() }
                .keyboardShortcut("p", modifiers: .command).disabled(model.busy || !model.voiceKnown || model.showSettings)
            Divider()
            // Solange die Einstellungen offen sind, ändert kein Befehl etwas dahinter.
            Button(L("Funktion: Verfremden", "Function: Disguise")) { model.chooseFunction("verfremden") }.keyboardShortcut("1", modifiers: [.command, .shift]).disabled(model.busy || model.showSettings)
            if model.expertMode {
                Button(L("Funktion: Editor", "Function: Editor")) { model.chooseFunction("editor") }.keyboardShortcut("3", modifiers: [.command, .shift]).disabled(model.busy || model.showSettings)
            }
            Button(L("Funktion: Stimme freistellen", "Function: Isolate a Voice")) { model.chooseFunction("freistellen") }.keyboardShortcut("2", modifiers: [.command, .shift]).disabled(model.busy || model.showSettings)
            Divider()
            Button(L("Weg A: Stimme umwandeln", "Method A: Convert Voice")) { model.chooseMode("a") }.keyboardShortcut("1", modifiers: .command).disabled(model.busy || model.showSettings)
            Button(L("Weg B: Transkript neu sprechen", "Method B: Re-speak Transcript")) { model.chooseMode("b") }.keyboardShortcut("2", modifiers: .command).disabled(model.busy || model.showSettings)
        }
        // Im Menü „Darstellung“ des Systems, nicht in einem zweiten gleichen Namens.
        CommandGroup(after: .toolbar) {
            Button(L("Schrift größer", "Larger Text")) { model.changeFont(1) }.keyboardShortcut("+", modifiers: .command).disabled(model.fontScale >= 2.0)
            Button(L("Schrift kleiner", "Smaller Text")) { model.changeFont(-1) }.keyboardShortcut("-", modifiers: .command).disabled(model.fontScale <= 1.0)
            Button(L("Normale Schriftgröße", "Normal Text Size")) { model.changeFont(0) }.keyboardShortcut("0", modifiers: .command)
            Divider()
        }
        CommandGroup(replacing: .help) {
            Button(L("Tiong-Handbuch", "Tiong Manual")) { model.openSettings("handbuch") }
            Button(L("Lizenzen", "Licenses")) { model.openSettings("lizenzen") }
            Divider()
            Button(L("Debugprotokoll im Finder zeigen", "Show Debug Log in Finder")) {
                let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Tiong")
                let file = dir.appendingPathComponent("debug.log")
                if FileManager.default.fileExists(atPath: file.path) { NSWorkspace.shared.activateFileViewerSelecting([file]) }
                else { NSWorkspace.shared.open(dir) }
            }
            .accessibilityHint(L("Zeigt das Protokoll der letzten Stunde. Es enthält Zeiten und Schritte, keinen Wortlaut und keine Spurnamen.",
                                   "Shows the log of the last hour. It contains times and steps, no wording and no track names."))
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
                Card(title: L("Tiong startet nicht", "Tiong does not start")) {
                    StateLabel(severity: "fehler", text: L("Die Netzsperre des Systems lässt sich nicht einschalten. Zum Schutz der Quellen arbeitet Tiong so nicht. Bitte wende dich an die Technik.",
                                                           "The system network lock cannot be turned on. To protect sources, Tiong does not work without it. Please contact technical support."))
                }.padding(18).frame(maxHeight: .infinity, alignment: .top).background(theme.background)
            }
        }
        .environment(\.theme, theme)
        .environment(\.fontScale, model.fontScale)
        .environment(\.openURL, OpenURLAction { _ in .discarded })      // Tiong öffnet nichts in anderen Programmen
        .preferredColorScheme(theme.name == "hoher_kontrast" ? .dark : nil)
        .frame(minWidth: 500, minHeight: 520)
        .id(model.uiLanguage)                                            // Sprachwechsel: alles neu zeichnen
    }
}
