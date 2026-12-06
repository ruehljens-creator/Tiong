// Erzeugt das Vorschaubild für Links auf das Repository (Social Preview, 1280 × 640).
//   swift tools/make_vorschau.swift assets/logo.jpeg app/Resources/Fonts assets/vorschau.png
import AppKit
import CoreText

let args = CommandLine.arguments
let logo = NSImage(contentsOfFile: args[1])!
func plex(_ name: String, _ size: CGFloat) -> NSFont {        // direkt aus der Datei, ohne Registrierung im System
    let url = URL(fileURLWithPath: args[2]).appendingPathComponent(name + ".otf") as CFURL
    let d = (CTFontManagerCreateFontDescriptorsFromURL(url) as! [CTFontDescriptor])[0]
    return CTFontCreateWithFontDescriptor(d, size, nil) as NSFont
}
let W = 1280, H = 640
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: W, pixelsHigh: H, bitsPerSample: 8, samplesPerPixel: 4,
                           hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
// Hintergrund in der Farbe der Logofläche, damit das Logo ohne Rand darin aufgeht
// (ein einfarbiges Stück des Logos, gestreckt: so laufen Fläche und Logo durch dieselbe Farbumrechnung)
let patch = NSRect(x: logo.size.width * 0.06, y: logo.size.height * 0.45, width: 4, height: 4)
logo.draw(in: NSRect(x: 0, y: 0, width: W, height: H), from: patch, operation: .copy, fraction: 1)

// Logo links: nur der innere Teil (die abgerundeten Ecken des JPEG sind weiß)
let s: CGFloat = 540, lx: CGFloat = 50, ly = (CGFloat(H) - s) / 2
let inset = logo.size.width * 0.1
logo.draw(in: NSRect(x: lx, y: ly, width: s, height: s),
          from: NSRect(x: inset, y: inset, width: logo.size.width - 2 * inset, height: logo.size.height - 2 * inset),
          operation: .sourceOver, fraction: 1)

let cream = NSColor(srgbRed: 0xF2/255, green: 0xEA/255, blue: 0xD3/255, alpha: 1)
let gold = NSColor(srgbRed: 0xF5/255, green: 0xB7/255, blue: 0x00/255, alpha: 1)
func text(_ t: String, _ font: String, _ size: CGFloat, _ color: NSColor, _ y: CGFloat) {
    NSAttributedString(string: t, attributes: [.font: plex(font, size), .foregroundColor: color])
        .draw(at: NSPoint(x: 640, y: y))
}
text("Tiong", "IBMPlexSans-Bold", 104, cream, 400)
text("Stimmverfremdung für Pro Tools", "IBMPlexSans-Medium", 38, cream, 335)
text("Voice anonymization for Pro Tools", "IBMPlexSans-Regular", 30, cream.withAlphaComponent(0.75), 288)
text("Alles lokal. Kein Datenabfluss.", "IBMPlexSans-Bold", 34, gold, 200)
text("macOS · Intel & Apple Silicon · Open Source", "IBMPlexSans-Regular", 26, cream.withAlphaComponent(0.75), 150)

NSGraphicsContext.current = nil
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: args[3]))
print("Geschrieben: \(args[3])")
