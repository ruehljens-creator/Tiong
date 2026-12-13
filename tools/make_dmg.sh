#!/bin/sh
# Baut ein eigenständiges Tiong-DMG für die Prozessorarchitektur dieses Rechners (Intel oder Apple Silicon).
# Die App enthält danach alles: Python, den Dienst, whisper.cpp, die Modelle und die Ersatzstimmen.
# Nichts wird zur Laufzeit nachgeladen. Voraussetzungen auf dem Baurechner: Swift/Xcode, uv mit Python 3.11,
# gebautes whisper.cpp unter spikes/vendor/whisper.cpp/build, Modelle unter spikes/models.
#
#   tools/make_dmg.sh            → dist/Tiong-<Version>-<intel|apple-silicon>.dmg
#   UV=/pfad/zu/uv tools/make_dmg.sh
#   MODELS=… WBIN=… tools/make_dmg.sh     Modelle und whisper.cpp von woanders (etwa beim Bau aus der öffentlichen Fassung)
#   TEILE_MB=1900 tools/make_dmg.sh       zusätzlich in Teile unter 2 GB zerlegen (GitHub-Releases): .dmg + .002.dmgpart …
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
UV="${UV:-uv}"
ARCH="$(uname -m)"
case "$ARCH" in x86_64) NAME=intel ;; arm64) NAME=apple-silicon ;; *) echo "Unbekannte Architektur $ARCH"; exit 1 ;; esac
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/backend/tiong/__init__.py")"
PY="$("$UV" python find 3.11)"
PYHOME="$(cd "$(dirname "$PY")/.." && pwd -P)"
WBIN="${WBIN:-$REPO/spikes/vendor/whisper.cpp/build/bin}"
MODELS="${MODELS:-$REPO/spikes/models}"
for f in "$WBIN/whisper-cli" "$MODELS/whisper/ggml-large-v3-turbo.bin" "$MODELS/chatterbox-ml/onnx/language_model_q4.onnx_data" \
         "$MODELS/separation/segmentation-3.0.onnx" "$MODELS/separation/tiger-speech-16k-6s.onnx" "$MODELS/denoise/dfn3/enc.onnx"; do
  [ -e "$f" ] || { echo "Fehlt: $f"; exit 1; }
done
file -L "$PY" | grep -q "$ARCH" || { echo "Python 3.11 ist nicht für $ARCH gebaut: $PY"; exit 1; }

echo "1/6 App bauen ($ARCH)"
(cd "$REPO/app" && ./build.sh >/dev/null)
APP="$REPO/app/build/Tiong.app"
RT="$APP/Contents/Resources/runtime"
mkdir -p "$RT"

echo "2/6 Python und Laufzeitpakete (nur requirements.lock, mit Prüfsummen)"
cp -R "$PYHOME" "$RT/python"
rm -f "$RT/python/lib/python3.11/EXTERNALLY-MANAGED"
# Keine Spuren des Baurechners: alte .pyc (mit dessen Pfaden), Startskripte mit absoluten Pfaden, Installationsname der libpython
find "$RT/python" -name __pycache__ -type d -prune -exec rm -rf {} +
sed -i '' "s|$PYHOME|/Applications/Tiong.app/Contents/Resources/runtime/python|g" "$RT/python/lib/python3.11/_sysconfigdata_"*.py
install_name_tool -id @rpath/libpython3.11.dylib "$RT/python/lib/libpython3.11.dylib"
"$UV" pip install -q --python "$RT/python/bin/python3.11" --require-hashes --no-deps -r "$REPO/backend/requirements.lock"
rm -rf "$RT/python/lib/python3.11/site-packages/pip" "$RT/python/lib/python3.11/site-packages/pip-"* \
       "$RT/python/lib/python3.11/idlelib" "$RT/python/lib/python3.11/tkinter" "$RT/python/lib/python3.11/turtledemo" \
       "$RT/python/lib/python3.11/test" "$RT/python/lib/python3.11/ensurepip" "$RT/python/share"
find "$RT/python/bin" -mindepth 1 ! -name 'python3*' -exec rm -rf {} +          # pip-Startskripte: absolute Pfade, unnötig

echo "3/6 Dienst"
mkdir -p "$RT/backend"
(cd "$REPO/backend" && tar --exclude='__pycache__' --exclude='*.pyc' -cf - tiong) | tar -xf - -C "$RT/backend"
# -s/-p: in den .pyc steht der Installationspfad, nicht der Pfad des Baurechners
"$RT/python/bin/python3.11" -m compileall -q -f -j 0 -s "$RT" -p /Applications/Tiong.app/Contents/Resources/runtime \
  "$RT/backend" "$RT/python/lib/python3.11" >/dev/null 2>&1 || true

echo "4/6 Spracherkennung (whisper.cpp)"
mkdir -p "$RT/whisper"
cp "$WBIN/whisper-cli" "$RT/whisper/"
cp -a "$WBIN"/*.dylib "$RT/whisper/"
for r in $(otool -l "$RT/whisper/whisper-cli" | awk '/LC_RPATH/{getline; getline; print $2}'); do
  install_name_tool -delete_rpath "$r" "$RT/whisper/whisper-cli"
done
install_name_tool -add_rpath "@executable_path" "$RT/whisper/whisper-cli"
for lib in "$RT/whisper"/*.dylib; do
  [ -L "$lib" ] && continue
  for r in $(otool -l "$lib" | awk '/LC_RPATH/{getline; getline; print $2}'); do install_name_tool -delete_rpath "$r" "$lib"; done
  install_name_tool -add_rpath "@loader_path" "$lib"
done

echo "5/6 Modelle und Ersatzstimmen"
mkdir -p "$RT/models/chatterbox-ml/onnx" "$RT/models/whisper" "$RT/voices"
for f in tokenizer.json tokenizer_config.json generation_config.json README.md; do cp "$MODELS/chatterbox-ml/$f" "$RT/models/chatterbox-ml/"; done
for f in speech_encoder conditional_decoder embed_tokens language_model_q4; do
  cp "$MODELS/chatterbox-ml/onnx/$f.onnx" "$MODELS/chatterbox-ml/onnx/$f.onnx_data" "$RT/models/chatterbox-ml/onnx/"
done
cp "$MODELS/whisper/ggml-large-v3-turbo.bin" "$RT/models/whisper/"
mkdir -p "$RT/models/separation"                                             # Stimme freistellen
cp "$MODELS/separation/segmentation-3.0.onnx" "$MODELS/separation/tiger-speech-16k-6s.onnx" "$RT/models/separation/"
mkdir -p "$RT/models/denoise/dfn3"                                           # Editor: Rauschminderung
D="$MODELS/denoise/dfn3"; cp "$D/enc.onnx" "$D/erb_dec.onnx" "$D/df_dec.onnx" "$D/LICENSE-MIT" "$D/LICENSE-APACHE" "$RT/models/denoise/dfn3/"
cp "$REPO/voices"/*.wav "$REPO/voices"/*.json "$RT/voices/"

echo "6/6 Signieren (ad hoc) und DMG"
strip -S "$APP/Contents/MacOS/Tiong"                                         # Objektpfade des Baurechners
# Sperre: Kein Pfad des Baurechners darf ausgeliefert werden (whisper.cpp dafür mit -ffile-prefix-map=<Quelle>=whisper.cpp bauen)
LEAK="$(LC_ALL=C grep -ral -e "$HOME" -e "$REPO" "$APP" --exclude-dir=models | sed "s|$APP/||" | head -5)"
[ -z "$LEAK" ] || { echo "Pfade des Baurechners in:"; echo "$LEAK"; exit 1; }
find "$RT" -type f \( -name '*.so' -o -name '*.dylib' \) -exec codesign --force --sign - {} \; 2>/dev/null
codesign --force --sign - "$RT/whisper/whisper-cli" "$RT/python/bin/python3.11"
codesign --force --sign - "$APP"
codesign --verify --deep "$APP"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Programme"
cp "$REPO/tools/dmg-LIES-MICH.txt" "$STAGE/Bitte zuerst lesen.txt"
mkdir -p "$REPO/dist"
OUT="$REPO/dist/Tiong-$VERSION-$NAME.dmg"
rm -f "$OUT"
hdiutil create -quiet -volname "Tiong $VERSION ($NAME)" -srcfolder "$STAGE" -fs HFS+ -format UDZO -imagekey zlib-level=6 "$OUT"
rm -rf "$STAGE"
(cd "$(dirname "$OUT")" && shasum -a 256 "$(basename "$OUT")" > "$(basename "$OUT").sha256")
echo "Fertig: $OUT ($(du -h "$OUT" | cut -f1))"
if [ -n "${TEILE_MB:-}" ]; then
  T="$REPO/dist/teile-$NAME"
  rm -rf "$T" && mkdir -p "$T"
  hdiutil segment -quiet -segmentSize "${TEILE_MB}m" -o "$T/Tiong-$VERSION-$NAME" "$OUT"
  (cd "$T" && shasum -a 256 * > "Tiong-$VERSION-$NAME.sha256")
  echo "Teile: $(ls "$T" | tr '\n' ' ')"
fi
