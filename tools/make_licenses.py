"""Erzeugt die Lizenzübersicht und die Lizenztexte, die Tiong in den Einstellungen zeigt.

Aufruf:  backend/.venv/bin/python tools/make_licenses.py
Quelle der Pakete ist backend/requirements.lock (genau das, was ausgeliefert wird); die Texte kommen aus den
installierten Paketen. Ein Test prüft, dass die Übersicht zur Lock-Datei passt.
"""
import importlib.metadata as md, pathlib, sys
REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "backend/tiong/docs"

# Lizenz je Paket, von Hand geprüft. Fehlt hier ein Paket der Lock-Datei, bricht das Skript ab.
LICENSE = {"annotated-doc": "MIT", "annotated-types": "MIT", "anyio": "MIT", "click": "BSD-3-Clause", "fastapi": "MIT",
           "grpcio": "Apache-2.0", "h11": "MIT", "numpy": "BSD-3-Clause (mit Anteilen unter 0BSD, MIT, Zlib und CC0-1.0)",
           "onnxruntime": "MIT", "opentelemetry-api": "Apache-2.0", "protobuf": "BSD-3-Clause", "py-ptsl": "BSD-3-Clause",
           "pydantic": "MIT", "pydantic-core": "MIT", "scipy": "BSD-3-Clause (enthält GCC-Laufzeitbibliotheken unter GPL-3.0 mit GCC Runtime Library Exception)",
           "starlette": "BSD-3-Clause", "tokenizers": "Apache-2.0", "typing-extensions": "PSF-2.0", "typing-inspection": "MIT", "uvicorn": "BSD-3-Clause"}

MIT_TEXT = """Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""


def locked() -> list[tuple[str, str]]:
    rows = [l.split(" ")[0].split("==") for l in (REPO / "backend/requirements.lock").read_text().splitlines() if "==" in l and not l.startswith((" ", "#"))]
    return sorted((n, v) for n, v in rows)


def texts(name: str) -> str:
    dist = md.distribution(name)
    files = [f for f in (dist.files or []) if ".dist-info" in str(f) and any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE"))]
    out = [dist.locate_file(f).read_text(encoding="utf-8", errors="replace").strip() for f in sorted(files, key=str)]
    return "\n\n".join(out) or (dist.metadata.get("License") or "").strip()


def main():
    pk = locked()
    missing = [n for n, _ in pk if n not in LICENSE]
    if missing:
        sys.exit(f"Lizenz nicht geprüft für: {missing}")
    L = ["# Lizenzen", "",
         "Tiong besteht aus eigener Software und aus den folgenden Bestandteilen anderer. Alle Bestandteile dürfen in einem "
         "Programm wie Tiong benutzt und weitergegeben werden. Die vollständigen Lizenztexte stehen weiter unten.", "",
         "## Modelle", "",
         "- **Chatterbox Multilingual** (Resemble AI), Stimmumwandlung und Sprachsynthese, als ONNX-Fassung – MIT",
         "- **Whisper large-v3-turbo** (OpenAI), Spracherkennung, im Format von whisper.cpp – MIT",
         "- **TIGER-speech** (Mohan Xu, Kai Li, Guo Chen, Xiaolin Hu; Tsinghua-Universität), Trennen gleichzeitig sprechender Stimmen "
         "in „Stimme freistellen“, als ONNX-Fassung – Gewichte Apache-2.0, Programmcode MIT.",
         "- **pyannote segmentation-3.0** (Hervé Bredin, CNRS), erkennt in „Stimme freistellen“, wer wann spricht – MIT. "
         "ONNX-Fassung aus dem Projekt sherpa-onnx (Apache-2.0).", "",
         "## Ersatzstimmen", "",
         "- 24 synthetische Stimmen, erzeugt mit dem Sprachmodell **Qwen3-TTS-12Hz-1.7B-VoiceDesign** (Alibaba, Qwen-Team) aus einer "
         "Textbeschreibung, ohne Aufnahme eines bestimmten Menschen – Apache-2.0. Ausgeliefert werden nur die erzeugten Aufnahmen, nicht das Modell.", "",
         "## Programme und Bibliotheken", "",
         f"- **Python {sys.version_info.major}.{sys.version_info.minor}** – PSF-2.0",
         "- **whisper.cpp** (Georgi Gerganov und Mitwirkende) – MIT",
         "- **PTSL-Protokolldefinition** für Pro Tools (Avid), enthalten in py-ptsl – Bedingungen des Avid-Entwicklerprogramms"]
    L += [f"- **{n} {v}** – {LICENSE[n]}" for n, v in pk]
    L += ["", "## Schrift und Bild", "",
          "- **IBM Plex Sans** (IBM) – SIL Open Font License 1.1",
          "- **Logo** – für Tiong mit einem KI-Bildgenerator erstellt", "",
          "## Nur bei der Entwicklung benutzt, nicht Teil von Tiong", "",
          "- **Qwen3-TTS** (Apache-2.0) und **PyTorch** (BSD-3-Clause) haben einmalig die Aufnahmen der Ersatzstimmen erzeugt.",
          "- **pytest** und weitere Prüfwerkzeuge.", ""]
    (OUT / "lizenzen.md").write_text("\n".join(L), encoding="utf-8")

    T = ["# Lizenztexte", "", "Die Texte stehen im Original, also auf Englisch.", ""]
    def add(title, body):
        T.extend([f"## {title}", "", "```", body.strip(), "```", ""])
    add("Chatterbox Multilingual – MIT", "MIT License\n\nCopyright (c) 2025 Resemble AI\n\n" + MIT_TEXT)
    add("Whisper (Modell) – MIT", "MIT License\n\nCopyright (c) 2022 OpenAI\n\n" + MIT_TEXT)
    add("TIGER-speech (Gewichte, JusperLee/TIGER-speech) – Apache-2.0", "Copyright Mohan Xu, Kai Li, Guo Chen, Xiaolin Hu.\n\n" + texts("opentelemetry-api"))
    add("TIGER (Programmcode, aus dem die ONNX-Fassung entstand) – MIT", (REPO / "spikes/vendor/TIGER/LICENSE").read_text())
    add("pyannote segmentation-3.0 – MIT", "MIT License\n\nCopyright (c) 2022 CNRS\n\n" + MIT_TEXT)
    add("sherpa-onnx (ONNX-Fassung von pyannote segmentation-3.0) – Apache-2.0", "Copyright the k2-fsa / sherpa-onnx authors.\n\n" + texts("opentelemetry-api"))
    add("Qwen3-TTS-12Hz-1.7B-VoiceDesign (Ersatzstimmen) – Apache-2.0", "Copyright Alibaba Cloud (Qwen Team).\n\n" + texts("opentelemetry-api"))
    add("whisper.cpp – MIT", (REPO / "spikes/vendor/whisper.cpp/LICENSE").read_text())
    add("IBM Plex Sans – SIL Open Font License 1.1", (REPO / "app/Resources/Fonts/IBM-Plex-LICENSE.txt").read_text())
    py = pathlib.Path(sys.base_prefix) / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/LICENSE.txt"
    add("Python – PSF-2.0", py.read_text(errors="replace") if py.exists() else "Python Software Foundation License Version 2, siehe https://docs.python.org/3/license.html")
    for n, v in pk:
        body = texts(n)
        if not body and LICENSE[n] == "Apache-2.0":            # das Paket bringt keinen Text mit: der Standardtext der Lizenz
            body = f"{n}: Copyright der jeweiligen Autoren.\n\n" + texts("opentelemetry-api")
        if not body:
            sys.exit(f"Kein Lizenztext gefunden für {n}")
        add(f"{n} {v} – {LICENSE[n]}", body)
    (OUT / "lizenztexte.md").write_text("\n".join(T), encoding="utf-8")
    print(f"{len(pk)} Pakete, lizenzen.md {len(L)} Zeilen, lizenztexte.md {sum(t.count(chr(10)) + 1 for t in T)} Zeilen")


if __name__ == "__main__":
    main()
