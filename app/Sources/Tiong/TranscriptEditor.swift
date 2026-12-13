import AppKit
import SwiftUI

/// Textfeld für das Transkript. Der Wortlaut ist schutzbedürftig, deshalb ist alles abgeschaltet, womit macOS Text
/// aus einem Feld an andere Programme oder Dienste reicht: Autokorrektur und Lernen, Schreibwerkzeuge, Dienste,
/// Nachschlagen im Kontextmenü, Teilen. Kopiertes bleibt auf diesem Rechner (kein Abgleich der Zwischenablage).
final class PlainTextView: NSTextView {
    /// Stand der Zwischenablage nach dem letzten Kopieren aus einem Transkript-Feld.
    static var copied = -1
    /// Am Ende der Freigabe: Liegt noch Text aus dem Transkript in der Zwischenablage, wird sie geleert.
    static func clearCopied() {
        if NSPasteboard.general.changeCount == copied { NSPasteboard.general.clearContents() }
        copied = -1
    }
    override var allowsCharacterPickerTouchBarItem: Bool { get { false } set {} }
    // Markierten Text nicht in andere Programme ziehen.
    override func dragSelection(with event: NSEvent, offset mouseOffset: NSSize, slideBack: Bool) -> Bool { false }

    override func menu(for event: NSEvent) -> NSMenu? {
        let m = NSMenu()
        m.addItem(withTitle: L("Ausschneiden", "Cut"), action: #selector(cut(_:)), keyEquivalent: "")
        m.addItem(withTitle: L("Kopieren", "Copy"), action: #selector(copy(_:)), keyEquivalent: "")
        m.addItem(withTitle: L("Einsetzen", "Paste"), action: #selector(paste(_:)), keyEquivalent: "")
        m.addItem(.separator())
        m.addItem(withTitle: L("Alles auswählen", "Select All"), action: #selector(selectAll(_:)), keyEquivalent: "")
        return m
    }

    override func copy(_ sender: Any?) {
        let r = selectedRange()
        guard r.length > 0 else { return }
        let pb = NSPasteboard.general
        pb.prepareForNewContents(with: .currentHostOnly)      // nicht über die „allgemeine Zwischenablage“ auf andere Geräte
        pb.setString((string as NSString).substring(with: r), forType: .string)
        Self.copied = pb.changeCount
    }
    override func cut(_ sender: Any?) {
        guard selectedRange().length > 0 else { return }
        copy(sender); insertText("", replacementRange: selectedRange())
    }
    override func paste(_ sender: Any?) { pasteAsPlainText(sender) }
    override func validRequestor(forSendType sendType: NSPasteboard.PasteboardType?, returnType: NSPasteboard.PasteboardType?) -> Any? { nil }   // keine Dienste
    override func quickLook(with event: NSEvent) {}                                    // kein Nachschlagen per kräftigem Druck
    // Die Tabulatortaste führt zum nächsten Feld; im Text hat ein Tabulator keinen Sinn.
    override func insertTab(_ sender: Any?) { window?.selectNextKeyView(self) }
    override func insertBacktab(_ sender: Any?) { window?.selectPreviousKeyView(self) }
}

struct TranscriptEditor: NSViewRepresentable {
    @Binding var text: String
    var scale: Double
    var color: NSColor
    var label: String

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true; scroll.drawsBackground = false; scroll.borderType = .noBorder
        let tv = PlainTextView(frame: NSRect(x: 0, y: 0, width: 200, height: 60))
        tv.delegate = context.coordinator
        tv.isRichText = false; tv.importsGraphics = false; tv.allowsUndo = true; tv.drawsBackground = false
        tv.isAutomaticSpellingCorrectionEnabled = false; tv.isAutomaticTextReplacementEnabled = false
        tv.isAutomaticQuoteSubstitutionEnabled = false; tv.isAutomaticDashSubstitutionEnabled = false
        tv.isAutomaticDataDetectionEnabled = false; tv.isAutomaticLinkDetectionEnabled = false
        tv.isAutomaticTextCompletionEnabled = false
        tv.isContinuousSpellCheckingEnabled = false; tv.isGrammarCheckingEnabled = false
        tv.smartInsertDeleteEnabled = false
        if #available(macOS 15.0, *) { tv.writingToolsBehavior = .none }
        tv.isVerticallyResizable = true; tv.isHorizontallyResizable = false
        tv.autoresizingMask = [.width]
        tv.textContainer?.widthTracksTextView = true
        tv.textContainerInset = NSSize(width: 2, height: 4)
        tv.string = text
        scroll.documentView = tv
        apply(tv)
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let tv = scroll.documentView as? PlainTextView else { return }
        context.coordinator.parent = self
        if tv.string != text { tv.string = text }
        apply(tv)
    }

    private func apply(_ tv: PlainTextView) {
        tv.font = NSFont(name: "IBM Plex Sans", size: 14 * scale) ?? .systemFont(ofSize: 14 * scale)
        tv.textColor = color; tv.insertionPointColor = color
        tv.setAccessibilityLabel(label)
    }

    final class Coordinator: NSObject, NSTextViewDelegate {
        var parent: TranscriptEditor
        init(_ p: TranscriptEditor) { parent = p }
        func textDidChange(_ notification: Notification) {
            if let tv = notification.object as? NSTextView { parent.text = tv.string }
        }
    }
}
