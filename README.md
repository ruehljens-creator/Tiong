<p align="center"><img src="assets/vorschau.png" alt="Tiong – Stimmverfremdung für Pro Tools. Alles lokal, kein Datenabfluss." width="720"></p>

<p align="center">
  <a href="../../releases/latest"><img alt="Download: neueste Version" src="https://img.shields.io/badge/Download-neueste%20Version-f5b700"></a>
  <img alt="macOS 13+, Intel und Apple Silicon" src="https://img.shields.io/badge/macOS-13%2B%20%C2%B7%20Intel%20%26%20Apple%20Silicon-243041">
  <img alt="Pro Tools 2026.4+" src="https://img.shields.io/badge/Pro%20Tools-2026.4%2B-243041">
  <img alt="100 % offline" src="https://img.shields.io/badge/offline-100%20%25-f5b700">
  <a href="LICENSE"><img alt="Lizenz MPL-2.0" src="https://img.shields.io/badge/Lizenz-MPL--2.0-243041"></a>
</p>

# Tiong – Stimmverfremdung für Pro Tools

Tiong verfremdet O-Töne direkt aus Pro Tools heraus, damit die sprechende Person nicht mehr an ihrer Stimme zu erkennen ist –
zum Schutz von Quellen, Informantinnen und Informanten. Das Ergebnis kommt samplegenau an dieselbe Stelle der Session zurück.
Gedacht für Redaktionen in Radio, Fernsehen und Podcast, die O-Töne anonymisieren müssen, ohne Audio in eine Cloud zu geben.

**[⬇ Herunterladen (Intel und Apple Silicon)](../../releases/latest)**

**Alles lokal, kein Datenabfluss.** Tiong rechnet vollständig auf dem eigenen Mac. Im Betrieb gibt es keine einzige Verbindung
ins Netz: keine Cloud, keine Telemetrie, keine Update-Abfragen, keine nachgeladenen Modelle. Das ist nicht nur versprochen,
sondern technisch erzwungen – Dienst, Rechenprozesse und App laufen in einer Sandbox des Betriebssystems, die nur Verbindungen
auf dem eigenen Rechner (Loopback) zulässt. Ein automatischer Test prüft das.

## Zwei Wege

- **Weg A – Stimmumwandlung:** Der O-Ton wird in eine andere Stimme umgerechnet. Timing und Sprechweise bleiben, das Ergebnis
  sitzt auf das Sample genau. Schnell und natürlich, schützt aber Wortwahl und Sprechmelodie nicht.
- **Weg B – Transkript und Neusprechen:** Der O-Ton wird lokal in Text umgewandelt. Du prüfst und bearbeitest den Text
  (Füllwörter, verräterische Formulierungen, Namen) und gibst ihn frei; erst dann spricht eine Ersatzstimme ihn neu.
  Stimme, Sprechmelodie, Dialekt und Atmer der Quelle verschwinden vollständig. Ohne Freigabe keine Synthese.

## Zusätzlich: Stimme freistellen

Eine zweite, eigene Funktion mit eigenem Reiter. Sie **verfremdet nicht**: Sprechen in einem O-Ton (Mono oder Stereo) mehrere
Personen, holt Tiong eine davon in den Vordergrund (die anderen um 3 bis 30 dB leiser) oder stellt sie ganz frei. Das Ergebnis
kommt samplegenau an dieselbe Stelle; Länge, Timing und Stereobild bleiben.

- Die Person wählst du über eine markierte Stelle, an der nur sie spricht (Referenz), oder Tiong erkennt die Stimmen selbst
  und bietet sie mit Hörprobe an.
- Auf Wunsch wird nur die freigestellte Person mit Weg A verfremdet und der Rest unverändert zurückgemischt. Vorsicht beim
  Quellenschutz: Im Rest kann die Originalstimme leise hörbar bleiben.
- Oder **alle Stimmen auf eigene Spuren:** Jede erkannte Person landet auf einer neuen Spur unter dem O-Ton, ohne Verfremdung.
- Grenzen: Gut bei Gesprächen mit Sprecherwechsel und kurzem Ins-Wort-Fallen. Schwach bei ähnlichen Stimmen, in halligen
  Räumen, bei langem gleichzeitigem Sprechen und bei mehr als zwei Stimmen gleichzeitig. Geräusche und Musik entfernt Tiong
  nicht. Einzelheiten im Handbuch unter „Stimme freistellen › Grenzen“.

## Für Fortgeschrittene: der Editor (Expertenmodus)

In den Einstellungen einschaltbar, dritter Reiter „Editor“. Auch der Editor **verfremdet nicht**: Er bearbeitet eine markierte
Stelle (bis 5 Minuten) mit Spektrogramm und in Ebenen, wie man es von Programmen zur Geräuschminderung kennt, und setzt das
Ergebnis samplegenau zurück.

- **Ebenen:** Tiong zerlegt die Stelle in „Geräusch“ (Rauschminderung mit DeepFilterNet3), jede erkannte Stimme und einen Rest.
  Jede Ebene lässt sich allein hören, leiser, lauter oder stumm machen – auf Wunsch nur in einem Zeit- und Frequenzbereich.
- **Gainline:** eine Lautstärkelinie für das Ganze oder je Ebene, mit der Maus, per Tastatur oder über Zahlenfelder.
- **Lautheit ausgleichen:** Tiong misst die Sprachlautheit (ITU-R BS.1770, wie der Momentary-Wert, nur über Sprache) und
  schlägt eine Gainline vor, die auf eine Ziellautheit bringt (Vorgabe −23 LUFS nach EBU R128) und große Schwankungen
  angleicht. Damit es natürlich klingt, bleibt die feine Dynamik erhalten, der Pegel ändert sich in der Sprache nur langsam,
  Pausen werden nicht angehoben und Spitzen bleiben unter −1 dBFS. Wie schnell die Korrektur arbeitet, stellt ein Regler ein.
- **Rauschminderung mit Profil** und **Brummfilter** (50/60 Hz mit Oberwellen).
- A/B-Vergleich, Schleife, „Hören, was entfernt wurde“, Rückgängig und Wiederholen. Wo nichts geändert wird, bleibt das Original
  Sample für Sample erhalten. Die Bearbeitung liegt nur im Arbeitsspeicher und wird nie gespeichert.

## Im Alltag

- **Deutsch und Englisch:** Oberfläche und Handbuch lassen sich umschalten; die Sprache des O-Tons (für Weg B) wählst du je Auftrag.
- **Überhang (Handles):** Tiong bearbeitet vor und hinter der Markierung etwas mit (Vorgabe je 1 Sekunde, 0 bis 5 Sekunden).
  Eingesetzt wird genau die Markierung; der Überhang liegt bearbeitet im Clip, falls du die Kanten aufziehst.
- **Sprechende Clipnamen:** Der Clipname sagt, was gemacht wurde (etwa „Tiong_Verfremdet-A_…“), nie Spur-, Session- oder Inhaltsnamen.
- **Weiterarbeiten:** Während Tiong rechnet, kannst du in Pro Tools weiterarbeiten.
- **Bedienungshilfen:** vollständig per Tastatur und mit VoiceOver bedienbar; Darstellung für Rot-Grün-Sehschwäche, hoher Kontrast, einstellbare Schriftgröße.

## Datenschutz und Quellenschutz

- Das Original wird nie als Stimmvorlage verwendet; eine Prüfung des Stimmabdrucks sichert das zusätzlich ab.
- In Weg B geht nur der freigegebene Text in die Sprachsynthese, kein Audio der Quelle.
- Das Original bleibt im Pro-Tools-Projekt und nirgends sonst. Exporte liegen nur Sekunden in einem Zwischenordner der Session
  und werden sofort gelöscht. Transkripte existieren nur im Arbeitsspeicher und werden danach verworfen.
- Ein freigegebenes Transkript läuft nach 30 Minuten Untätigkeit ab; das Fenster ist aus Bildschirmaufnahmen ausgenommen.
- Das Debugprotokoll reicht nur eine Stunde zurück und enthält weder Wortlaut noch Spur- oder Sessionnamen.
- Ein optionaler MCP-Server (Bedienung durch andere Programme) ist standardmäßig aus und nur mit deutlichem Warnhinweis
  einschaltbar; Inhalte gibt er nur in einer zweiten, eigens bestätigten Stufe heraus.

## Voraussetzungen

- macOS 13 oder neuer, Intel oder Apple Silicon
- Pro Tools 2026.4 oder neuer (Steuerung ausschließlich über die offizielle Schnittstelle PTSL)

## Installieren

Fertige DMGs (je rund 3,1 GB, alles enthalten, offline installierbar) gibt es unter
[Releases](../../releases) getrennt für Intel und Apple Silicon. Weil GitHub Dateien nur bis 2 GB annimmt, besteht jede
Fassung aus zwei Teilen: `Tiong-…-<intel|apple-silicon>.dmg` und `….002.dmgpart`. Lade beide in denselben Ordner und öffne
die `.dmg`-Datei; macOS setzt die Teile selbst zusammen. Prüfsummen stehen in der `.sha256`-Datei daneben.
Selbst bauen: `tools/make_dmg.sh` auf einem Mac der jeweiligen Architektur (siehe Kopf des Skripts). Bedienung, Grenzen
des Quellenschutzes und Fehlerbehebung stehen im Handbuch: [`backend/tiong/docs/handbuch.md`](backend/tiong/docs/handbuch.md).

## Aufbau

| Teil | Technik |
|---|---|
| Oberfläche | SwiftUI (`app/`), nur Client der lokalen API |
| Dienst | Python, FastAPI auf 127.0.0.1 (`backend/tiong/`) |
| Stimmumwandlung und Sprachsynthese | Chatterbox Multilingual (MIT) über ONNX Runtime |
| Spracherkennung | whisper.cpp mit Whisper large-v3-turbo (MIT) |
| Stimme freistellen | pyannote segmentation-3.0 (MIT) und TIGER-speech (Gewichte Apache-2.0, Code MIT) über ONNX Runtime, Stimmabdruck aus Chatterbox |
| Editor: Rauschminderung | DeepFilterNet3 (MIT oder Apache-2.0) über ONNX Runtime; Spektrogramm in der App mit Accelerate |
| Ersatzstimmen | 24 synthetische Stimmen (`voices/`), erzeugt mit Qwen3-TTS VoiceDesign (Apache-2.0); keine Aufnahme eines bestimmten Menschen |
| Schrift | IBM Plex Sans (SIL OFL 1.1) |

Tests: `cd backend && python -m pytest -q tests`. Die Modellgewichte sind nicht im Repository; `tools/dev-setup.sh` zeigt,
wo sie für die Entwicklung erwartet werden.

## In English

**Tiong** anonymizes voices in Pro Tools recordings to protect sources and whistleblowers – entirely on your Mac, with no network
connection at all (enforced by a macOS sandbox). Two ways: **voice conversion** (sample-accurate, keeps timing and delivery) or
**transcribe, edit and re-speak** with a synthetic voice (removes voice, accent, wording cues). Built with SwiftUI, Python,
whisper.cpp and Chatterbox via ONNX Runtime. A separate function, **Isolate a voice**, brings one of several speakers to the
foreground, isolates it or puts every voice on its own track (no disguise; pyannote segmentation and TIGER via ONNX Runtime).
An optional **expert editor** works like spectral repair software: it splits a passage into layers (noise via DeepFilterNet3,
each voice, rest), offers gain lines, profile noise reduction and a hum filter, and **levels speech loudness** to a target
(default −23 LUFS, EBU R128) with a natural-sounding gain line suggestion. Handles, descriptive clip names, full keyboard and
VoiceOver support. User interface and manual in German and English. Downloads for Intel and Apple Silicon:
see [Releases](../../releases/latest).

## Lizenz

Tiong steht unter der **Mozilla Public License 2.0** (`LICENSE`). Kurz: Du darfst Tiong frei nutzen, verändern und weitergeben,
auch zusammen mit eigenem, geschlossenem Code. Wer Dateien von Tiong verändert und weitergibt, legt diese veränderten Dateien
ebenfalls unter der MPL 2.0 offen. Verwendete Bibliotheken, Modelle und die Schrift haben eigene Lizenzen; die Übersicht steht in
[`backend/tiong/docs/lizenzen.md`](backend/tiong/docs/lizenzen.md).
