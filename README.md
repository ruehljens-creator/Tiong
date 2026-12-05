# Tiong – Stimmverfremdung für Pro Tools

Tiong verfremdet O-Töne direkt aus Pro Tools heraus, damit die sprechende Person nicht mehr an ihrer Stimme zu erkennen ist –
zum Schutz von Quellen, Informantinnen und Informanten. Das Ergebnis kommt samplegenau an dieselbe Stelle der Session zurück.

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

Fertige DMGs (je rund 3 GB, alles enthalten, offline installierbar) gibt es unter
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
| Ersatzstimmen | 24 synthetische Stimmen (`voices/`), erzeugt mit Qwen3-TTS VoiceDesign (Apache-2.0); keine Aufnahme eines bestimmten Menschen |
| Schrift | IBM Plex Sans (SIL OFL 1.1) |

Tests: `cd backend && python -m pytest -q tests`. Die Modellgewichte sind nicht im Repository; `tools/dev-setup.sh` zeigt,
wo sie für die Entwicklung erwartet werden.

## Lizenz

Tiong steht unter der **Mozilla Public License 2.0** (`LICENSE`). Kurz: Du darfst Tiong frei nutzen, verändern und weitergeben,
auch zusammen mit eigenem, geschlossenem Code. Wer Dateien von Tiong verändert und weitergibt, legt diese veränderten Dateien
ebenfalls unter der MPL 2.0 offen. Verwendete Bibliotheken, Modelle und die Schrift haben eigene Lizenzen; die Übersicht steht in
[`backend/tiong/docs/lizenzen.md`](backend/tiong/docs/lizenzen.md).
