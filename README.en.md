<p align="center"><img src="assets/vorschau.png" alt="Tiong – voice disguise for Pro Tools. Everything local, no data leaves your Mac." width="720"></p>

<p align="center">
  <a href="../../releases/latest"><img alt="Download: latest version" src="https://img.shields.io/badge/Download-latest%20version-f5b700"></a>
  <img alt="macOS 13+, Intel and Apple Silicon" src="https://img.shields.io/badge/macOS-13%2B%20%C2%B7%20Intel%20%26%20Apple%20Silicon-243041">
  <img alt="Pro Tools 2026.4+" src="https://img.shields.io/badge/Pro%20Tools-2026.4%2B-243041">
  <img alt="100 % offline" src="https://img.shields.io/badge/offline-100%20%25-f5b700">
  <a href="LICENSE"><img alt="License MPL-2.0" src="https://img.shields.io/badge/License-MPL--2.0-243041"></a>
</p>

<p align="center"><a href="README.md">Deutsch</a> · <b>English</b></p>

# Tiong – voice disguise for Pro Tools

Tiong disguises recorded interviews straight from Pro Tools so the speaker can no longer be recognised by their voice –
to protect sources and whistleblowers. The result returns sample-accurately to the same position in the session.
Made for radio, TV and podcast newsrooms that need to anonymise recordings without handing audio to a cloud service.

**[⬇ Download (Intel and Apple Silicon)](../../releases/latest)**

**Everything local, no data leaves your Mac.** Tiong computes entirely on your own Mac. In operation there is not a single
network connection: no cloud, no telemetry, no update checks, no downloaded models. This is not just a promise but enforced
technically – the service, the worker processes and the app run in an operating-system sandbox that only allows connections
on the machine itself (loopback). An automated test checks this.

## Two ways

- **Way A – voice conversion:** The recording is converted into a different voice. Timing and delivery stay, the result lines
  up to the sample. Fast and natural, but it does not protect word choice or speech melody.
- **Way B – transcribe and re-speak:** The recording is transcribed locally. You check and edit the text (filler words,
  revealing phrases, names) and approve it; only then does a replacement voice speak it anew. The source's voice, speech
  melody, dialect and breaths disappear completely. No approval, no synthesis.

## Also: isolate a voice

A second, separate function with its own tab. It **does not disguise**: when several people speak in a recording (mono or
stereo), Tiong brings one of them to the foreground (the others 3 to 30 dB quieter) or isolates them completely. The result
returns sample-accurately to the same position; length, timing and stereo image stay.

- You choose the person by marking a passage where only they speak (reference), or Tiong detects the voices itself and offers
  them with a preview.
- Optionally only the isolated person is disguised with Way A and the rest is mixed back unchanged. Careful with source
  protection: the original voice may remain faintly audible in the rest.
- Or **every voice on its own track:** each detected person lands on a new track below the recording, without disguise.
- Limits: good for conversations with turn-taking and brief interruptions. Weak with similar voices, in reverberant rooms,
  with long overlapping speech and with more than two voices at once. Tiong does not remove noise or music. Details in the
  manual under “Isolate a voice › Limits”.

## For advanced users: the editor (expert mode)

Switched on in the settings, third tab “Editor”. The editor **does not disguise** either: it edits a marked passage (up to
5 minutes) with a spectrogram and in layers, as known from noise-reduction software, and puts the result back sample-accurately.

- **Layers:** Tiong splits the passage into “noise” (noise reduction with DeepFilterNet3), each detected voice and a rest.
  Each layer can be soloed, made quieter, louder or muted – optionally only within a time and frequency range.
- **Gain line:** a volume line for the whole passage or per layer, with the mouse, by keyboard or via number fields.
- **Level loudness:** Tiong measures speech loudness (ITU-R BS.1770, like the momentary value, but over speech only) and
  suggests a gain line that brings it to a target loudness (default −23 LUFS per EBU R128) and evens out large fluctuations.
  To keep it natural, fine dynamics are preserved, the level changes only slowly within speech, pauses are not raised and
  peaks stay below −1 dBFS. A slider sets how quickly the correction reacts.
- **Profile noise reduction** and **hum filter** (50/60 Hz with harmonics).
- A/B comparison, loop, “hear what was removed”, undo and redo. Where nothing is changed, the original stays identical sample
  for sample. Edits live only in memory and are never saved.

## Day to day

- **German and English:** user interface and manual can be switched; the language of the recording (for Way B) is chosen per job.
- **Handles:** Tiong also processes a little before and after the selection (default 1 second each, 0 to 5 seconds).
  Exactly the selection is inserted; the handles are processed inside the clip in case you pull the edges out.
- **Descriptive clip names:** the clip name says what was done (such as “Tiong_Disguised-A_…” with an English interface), never track, session or content names.
- **Keep working:** while Tiong computes, you can keep working in Pro Tools.
- **Accessibility:** fully operable by keyboard and with VoiceOver; colours for red-green colour blindness, high contrast, adjustable font size.

## Privacy and source protection

- The original is never used as a voice template; a voiceprint check adds a further safeguard.
- In Way B only the approved text goes into speech synthesis, no audio of the source.
- The original stays in the Pro Tools project and nowhere else. Exports sit in a temporary folder of the session for seconds
  only and are deleted at once. Transcripts exist only in memory and are discarded afterwards.
- An approved transcript expires after 30 minutes of inactivity; its window is excluded from screen recordings.
- The debug log reaches back one hour only and contains neither wording nor track or session names.
- An optional MCP server (control by other programs) is off by default and can only be switched on behind a clear warning;
  it releases content only in a second, separately confirmed stage.

## Requirements

- macOS 13 or later, Intel or Apple Silicon
- Pro Tools 2026.4 or later (controlled exclusively through the official PTSL interface)

## Install

Ready-made DMGs (about 3.1 GB each, everything included, installable offline) are available under
[Releases](../../releases), separately for Intel and Apple Silicon. Because GitHub accepts files only up to 2 GB, each
edition consists of two parts: `Tiong-…-<intel|apple-silicon>.dmg` and `….002.dmgpart`. Download both into the same folder
and open the `.dmg` file; macOS joins the parts itself. Checksums are in the `.sha256` file next to them.
Build it yourself: `tools/make_dmg.sh` on a Mac of the respective architecture (see the head of the script). Operation, limits
of source protection and troubleshooting are in the manual: [`backend/tiong/docs/handbuch_en.md`](backend/tiong/docs/handbuch_en.md).

## Architecture

| Part | Technology |
|---|---|
| User interface | SwiftUI (`app/`), only a client of the local API |
| Service | Python, FastAPI on 127.0.0.1 (`backend/tiong/`) |
| Voice conversion and speech synthesis | Chatterbox Multilingual (MIT) via ONNX Runtime |
| Speech recognition | whisper.cpp with Whisper large-v3-turbo (MIT) |
| Isolate a voice | pyannote segmentation-3.0 (MIT) and TIGER-speech (weights Apache-2.0, code MIT) via ONNX Runtime, voiceprint from Chatterbox |
| Editor: noise reduction | DeepFilterNet3 (MIT or Apache-2.0) via ONNX Runtime; spectrogram in the app with Accelerate |
| Replacement voices | 24 synthetic voices (`voices/`), created with Qwen3-TTS VoiceDesign (Apache-2.0); no recording of any real person |
| Font | IBM Plex Sans (SIL OFL 1.1) |

Tests: `cd backend && python -m pytest -q tests`. The model weights are not in the repository; `tools/dev-setup.sh` shows
where they are expected for development.

## License

Tiong is licensed under the **Mozilla Public License 2.0** (`LICENSE`). In short: you may use, modify and share Tiong freely,
also together with your own closed code. Anyone who modifies and shares files of Tiong must make those modified files
available under the MPL 2.0 as well. Libraries, models and the font used have their own licenses; the overview is in
[`backend/tiong/docs/lizenzen_en.md`](backend/tiong/docs/lizenzen_en.md).
