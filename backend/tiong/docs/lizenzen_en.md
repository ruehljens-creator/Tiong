# Licenses

Tiong consists of its own software and the following third-party components. All components may be used and distributed in a program such as Tiong. The full license texts are given further below.

## Models

- **Chatterbox Multilingual** (Resemble AI), voice conversion and speech synthesis, as an ONNX version – MIT
- **Whisper large-v3-turbo** (OpenAI), speech recognition, in whisper.cpp format – MIT
- **TIGER-speech** (Mohan Xu, Kai Li, Guo Chen, Xiaolin Hu; Tsinghua University), separation of simultaneously speaking voices in “Isolate a voice”, as an ONNX version – weights Apache-2.0, program code MIT.
- **pyannote segmentation-3.0** (Hervé Bredin, CNRS), detects who speaks when in “Isolate a voice” – MIT. ONNX version from the sherpa-onnx project (Apache-2.0).
- **DeepFilterNet3** (Hendrik Schröter), noise reduction in the editor, as the author’s ONNX version – code and weights MIT or Apache-2.0 at your option; Tiong uses them under MIT. The signal processing around the model was rewritten for Tiong.

## Replacement voices

- 24 synthetic voices, generated with the speech model **Qwen3-TTS-12Hz-1.7B-VoiceDesign** (Alibaba, Qwen team) from a text description, without a recording of any specific person – Apache-2.0. Only the generated recordings are distributed, not the model.

## Programs and libraries

- **Python 3.11** – PSF-2.0
- **whisper.cpp** (Georgi Gerganov and contributors) – MIT
- **PTSL protocol definition** for Pro Tools (Avid), included in py-ptsl – terms of the Avid developer program
- **annotated-doc 0.0.7** – MIT
- **annotated-types 0.8.0** – MIT
- **anyio 4.16.0** – MIT
- **click 8.5.1** – BSD-3-Clause
- **fastapi 0.165.1** – MIT
- **grpcio 1.76.0** – Apache-2.0
- **h11 0.16.0** – MIT
- **numpy 2.4.6** – BSD-3-Clause (with parts under 0BSD, MIT, Zlib and CC0-1.0)
- **onnxruntime 1.23.2** – MIT
- **opentelemetry-api 1.45.3** – Apache-2.0
- **protobuf 6.31.1** – BSD-3-Clause
- **py-ptsl 601.1.0** – BSD-3-Clause
- **pydantic 2.14.4** – MIT
- **pydantic-core 2.50.5** – MIT
- **scipy 1.17.1** – BSD-3-Clause (includes GCC runtime libraries under GPL-3.0 with GCC Runtime Library Exception)
- **starlette 1.10.0** – BSD-3-Clause
- **tokenizers 0.23.3** – Apache-2.0
- **typing-extensions 4.16.0** – PSF-2.0
- **typing-inspection 0.4.5** – MIT
- **uvicorn 0.55.0** – BSD-3-Clause

## Font and image

- **IBM Plex Sans** (IBM) – SIL Open Font License 1.1
- **Logo** – created for Tiong with an AI image generator

## Used only during development, not part of Tiong

- **Qwen3-TTS** (Apache-2.0) and **PyTorch** (BSD-3-Clause) generated the recordings of the replacement voices once.
- **pytest** and other testing tools.
