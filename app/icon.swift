// Erzeugt aus dem Logo die Symbolbilder: Ecken transparent (das JPEG hat weiße Ecken), in allen Größen für das App-Symbol.
// Aufruf: swift icon.swift <logo.jpeg> <ausgabeordner.iconset> <logo.png>
import AppKit

let args = CommandLine.arguments
guard args.count == 4, let src = NSImage(contentsOfFile: args[1]), let cg = src.cgImage(forProposedRect: nil, context: nil, hints: nil) else { exit(1) }

func render(_ px: Int) -> Data {
    let ctx = CGContext(data: nil, width: px, height: px, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let r = CGRect(x: 0, y: 0, width: px, height: px)
    ctx.addPath(CGPath(roundedRect: r.insetBy(dx: CGFloat(px) * 0.004, dy: CGFloat(px) * 0.004), cornerWidth: CGFloat(px) * 0.165, cornerHeight: CGFloat(px) * 0.165, transform: nil))
    ctx.clip()
    ctx.interpolationQuality = .high
    ctx.draw(cg, in: r)
    return NSBitmapImageRep(cgImage: ctx.makeImage()!).representation(using: .png, properties: [:])!
}

try FileManager.default.createDirectory(atPath: args[2], withIntermediateDirectories: true)
for (name, px) in [("16x16", 16), ("16x16@2x", 32), ("32x32", 32), ("32x32@2x", 64), ("128x128", 128), ("128x128@2x", 256),
                   ("256x256", 256), ("256x256@2x", 512), ("512x512", 512), ("512x512@2x", 1024)] {
    try render(px).write(to: URL(fileURLWithPath: "\(args[2])/icon_\(name).png"))
}
try render(256).write(to: URL(fileURLWithPath: args[3]))
