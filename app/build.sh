#!/bin/sh
# Baut Tiong.app nach app/build/. Mit UNIVERSAL=1 für Intel und Apple Silicon zugleich.
set -eu
cd "$(dirname "$0")"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' ../backend/tiong/__init__.py)"
if [ "${UNIVERSAL:-0}" = "1" ]; then
  swift build -c release --arch arm64 --arch x86_64
  BIN=.build/apple/Products/Release/Tiong
else
  swift build -c release
  BIN=.build/release/Tiong
fi
APP=build/Tiong.app
rm -rf build && mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/Fonts" build/Tiong.iconset
cp "$BIN" "$APP/Contents/MacOS/Tiong"
cp Resources/Fonts/* "$APP/Contents/Resources/Fonts/"
cp ../backend/tiong/loopback.sb "$APP/Contents/Resources/loopback.sb"   # dieselbe Netzsperre wie der Dienst
swift icon.swift ../assets/logo.jpeg build/Tiong.iconset "$APP/Contents/Resources/logo.png"
iconutil -c icns build/Tiong.iconset -o "$APP/Contents/Resources/Tiong.icns"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Tiong</string>
  <key>CFBundleDisplayName</key><string>Tiong</string>
  <key>CFBundleIdentifier</key><string>app.tiong.Tiong</string>
  <key>CFBundleExecutable</key><string>Tiong</string>
  <key>CFBundleIconFile</key><string>Tiong</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleDevelopmentRegion</key><string>de</string>
  <key>CFBundleLocalizations</key><array><string>de</string></array>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
</dict></plist>
PLIST
codesign --force --sign - "$APP" >/dev/null 2>&1
echo "Gebaut: $(pwd)/$APP (Version $VERSION, $(lipo -archs "$APP/Contents/MacOS/Tiong"))"
