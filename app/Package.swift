// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "Tiong",
    platforms: [.macOS(.v13)],
    targets: [
        .executableTarget(name: "Tiong", path: "Sources/Tiong", swiftSettings: [.unsafeFlags(["-swift-version", "5"])]),
    ]
)
