#!/bin/sh
# Entwicklungs-Einrichtung auf diesem Rechner: verbindet den Tiong-Ordner in ~/Library mit den Modellen aus spikes/
# und schreibt launch.json, aus der die App liest, wie sie den Dienst startet. Ersetzt später der Installer.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SUP="$HOME/Library/Application Support/Tiong"
mkdir -p "$SUP/models" "$SUP/voices"
ln -sfn "$REPO/spikes/models/chatterbox-ml" "$SUP/models/chatterbox-ml"
ln -sfn "$REPO/spikes/models/whisper" "$SUP/models/whisper"
ln -sfn "$REPO/spikes/models/separation" "$SUP/models/separation"      # Stimme freistellen
ln -sfn "$REPO/spikes/models/denoise" "$SUP/models/denoise"            # Editor: Rauschminderung (DeepFilterNet3)
cat > "$SUP/launch.json" <<JSON
{
  "python": "$REPO/backend/.venv/bin/python",
  "backend_dir": "$REPO/backend",
  "env": {"TIONG_WHISPER_BIN": "$REPO/spikes/vendor/whisper.cpp/build/bin/whisper-cli"}
}
JSON
# Ersatzstimmen aus dem Repository (erzeugt mit tools/make_voices.py); alte Teststimmen verschwinden.
rm -f "$SUP/voices"/*.wav "$SUP/voices"/*.json      # der Ordner spiegelt genau das Repository
cp "$REPO/voices"/*.wav "$REPO/voices"/*.json "$SUP/voices/"
chmod 700 "$SUP"
echo "Eingerichtet: $SUP"
ls "$SUP" "$SUP/voices"
