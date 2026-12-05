import SwiftUI

/// Zeigt Handbuch und Lizenzen. Ein kleiner eigener Leser für genau die Formen, die diese Texte benutzen:
/// Überschriften, Absätze, Listen und wörtliche Blöcke. Nichts davon ist anklickbar, nichts wird nachgeladen.
struct MarkdownView: View {
    @Environment(\.theme) var theme
    @Environment(\.fontScale) var scale
    var blocks: [MarkdownBlock]
    var lazy = false

    var body: some View {
        // Nur die Lizenztexte (rund 250 000 Zeichen) werden träge aufgebaut. Handbuch und Übersicht stehen ganz im Baum,
        // damit VoiceOver alle Überschriften findet.
        Group {
            if lazy { LazyVStack(alignment: .leading, spacing: 8) { rows } } else { VStack(alignment: .leading, spacing: 8) { rows } }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var rows: some View {
        ForEach(blocks) { b in
            switch b.kind {
            case .heading(let level):
                Text(b.text).plexFont(level == 1 ? .title2 : (level == 2 ? .title3 : .headline), .bold)
                    .padding(.top, level == 1 ? 4 : 10).accessibilityAddTraits(.isHeader)
                    .accessibilityHeading(level == 1 ? .h1 : (level == 2 ? .h2 : .h3))
            case .item(let marker):
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(marker).plexFont(.body).foregroundColor(theme.secondary).accessibilityHidden(marker == "•")
                    inline(b.text)
                }
                .accessibilityElement(children: .combine)
            case .code:
                Text(b.text).font(.system(size: 12 * scale, design: .monospaced)).foregroundColor(theme.text)
                    .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
            case .paragraph:
                inline(b.text)
            }
        }
    }

    private func inline(_ s: String) -> some View {
        let a = (try? AttributedString(markdown: s, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))) ?? AttributedString(s)
        return Text(a).plexFont(.body).foregroundColor(theme.text).fixedSize(horizontal: false, vertical: true)
    }
}

struct MarkdownBlock: Identifiable {
    enum Kind { case heading(Int), paragraph, item(String), code }
    var id: Int
    var kind: Kind
    var text: String

    static func parse(_ markdown: String) -> [MarkdownBlock] {
        var out: [MarkdownBlock] = [], para: [String] = [], code: [String] = [], inCode = false
        func add(_ k: Kind, _ t: String) { out.append(MarkdownBlock(id: out.count, kind: k, text: t)) }
        func flush() { if !para.isEmpty { add(.paragraph, para.joined(separator: " ")); para = [] } }
        func flushCode() {      // lange wörtliche Blöcke absatzweise, damit die Anzeige träge bleiben kann
            let t = code.joined(separator: "\n").trimmingCharacters(in: .newlines); code = []
            if !t.isEmpty { add(.code, t) }
        }
        for raw in markdown.components(separatedBy: "\n") {
            if raw.hasPrefix("```") { if inCode { flushCode() } else { flush() }; inCode.toggle(); continue }
            if inCode {
                if raw.trimmingCharacters(in: .whitespaces).isEmpty { flushCode() } else { code.append(raw) }
                continue
            }
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.isEmpty { flush(); continue }
            if line.hasPrefix("#") {
                flush()
                let level = line.prefix { $0 == "#" }.count
                add(.heading(level), String(line.dropFirst(level)).trimmingCharacters(in: .whitespaces))
            } else if line.hasPrefix("- ") || line.hasPrefix("* ") {
                flush(); add(.item("•"), String(line.dropFirst(2)))
            } else if let dot = line.firstIndex(of: "."), line[..<dot].allSatisfy(\.isNumber), !line[..<dot].isEmpty,
                      line[line.index(after: dot)...].hasPrefix(" ") {
                flush(); add(.item(String(line[...dot])), String(line[line.index(dot, offsetBy: 2)...]))
            } else {
                para.append(line)
            }
        }
        flush(); flushCode()
        return out
    }
}
