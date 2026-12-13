# Lizenzen

Tiong besteht aus eigener Software und aus den folgenden Bestandteilen anderer. Alle Bestandteile dürfen in einem Programm wie Tiong benutzt und weitergegeben werden. Die vollständigen Lizenztexte stehen weiter unten.

## Modelle

- **Chatterbox Multilingual** (Resemble AI), Stimmumwandlung und Sprachsynthese, als ONNX-Fassung – MIT
- **Whisper large-v3-turbo** (OpenAI), Spracherkennung, im Format von whisper.cpp – MIT
- **TIGER-speech** (Mohan Xu, Kai Li, Guo Chen, Xiaolin Hu; Tsinghua-Universität), Trennen gleichzeitig sprechender Stimmen in „Stimme freistellen“, als ONNX-Fassung – Gewichte Apache-2.0, Programmcode MIT.
- **pyannote segmentation-3.0** (Hervé Bredin, CNRS), erkennt in „Stimme freistellen“, wer wann spricht – MIT. ONNX-Fassung aus dem Projekt sherpa-onnx (Apache-2.0).
- **DeepFilterNet3** (Hendrik Schröter), Rauschminderung im Editor, als ONNX-Fassung des Autors – Code und Gewichte wahlweise MIT oder Apache-2.0; Tiong nutzt sie unter MIT. Die Signalverarbeitung um das Modell herum ist für Tiong neu geschrieben.

## Ersatzstimmen

- 24 synthetische Stimmen, erzeugt mit dem Sprachmodell **Qwen3-TTS-12Hz-1.7B-VoiceDesign** (Alibaba, Qwen-Team) aus einer Textbeschreibung, ohne Aufnahme eines bestimmten Menschen – Apache-2.0. Ausgeliefert werden nur die erzeugten Aufnahmen, nicht das Modell.

## Programme und Bibliotheken

- **Python 3.11** – PSF-2.0
- **whisper.cpp** (Georgi Gerganov und Mitwirkende) – MIT
- **PTSL-Protokolldefinition** für Pro Tools (Avid), enthalten in py-ptsl – Bedingungen des Avid-Entwicklerprogramms
- **annotated-doc 0.0.7** – MIT
- **annotated-types 0.8.0** – MIT
- **anyio 4.16.0** – MIT
- **click 8.5.1** – BSD-3-Clause
- **fastapi 0.165.1** – MIT
- **grpcio 1.76.0** – Apache-2.0
- **h11 0.16.0** – MIT
- **numpy 2.4.6** – BSD-3-Clause (mit Anteilen unter 0BSD, MIT, Zlib und CC0-1.0)
- **onnxruntime 1.23.2** – MIT
- **opentelemetry-api 1.45.3** – Apache-2.0
- **protobuf 6.31.1** – BSD-3-Clause
- **py-ptsl 601.1.0** – BSD-3-Clause
- **pydantic 2.14.4** – MIT
- **pydantic-core 2.50.5** – MIT
- **scipy 1.17.1** – BSD-3-Clause (enthält GCC-Laufzeitbibliotheken unter GPL-3.0 mit GCC Runtime Library Exception)
- **starlette 1.10.0** – BSD-3-Clause
- **tokenizers 0.23.3** – Apache-2.0
- **typing-extensions 4.16.0** – PSF-2.0
- **typing-inspection 0.4.5** – MIT
- **uvicorn 0.55.0** – BSD-3-Clause

## Schrift und Bild

- **IBM Plex Sans** (IBM) – SIL Open Font License 1.1
- **Logo** – für Tiong mit einem KI-Bildgenerator erstellt

## Nur bei der Entwicklung benutzt, nicht Teil von Tiong

- **Qwen3-TTS** (Apache-2.0) und **PyTorch** (BSD-3-Clause) haben einmalig die Aufnahmen der Ersatzstimmen erzeugt.
- **pytest** und weitere Prüfwerkzeuge.
