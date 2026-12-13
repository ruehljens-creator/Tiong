"""Spracherkennung mit whisper.cpp (MIT) als Kindprozess – ohne Netz (Sandbox), mit niedriger Priorität.

Datenschutz: Das Audio geht über stdin hinein, das Transkript kommt über stdout zurück. Es entsteht keine Datei,
weder mit dem O-Ton noch mit dem Wortlaut. Endet der Dienst, reißt die Pipe ab und der Kindprozess endet mit;
zusätzlich läuft er in einer eigenen Prozessgruppe, die kill_all() beim Beenden des Dienstes abräumt.

Auf Intel-Macs wird die GPU abgeschaltet: Metal liefert dort zerstörte Ausgaben (Spike 1).
"""
from __future__ import annotations
import io, json, logging, os, platform, re, signal, subprocess, threading, time, wave
from pathlib import Path
import numpy as np
from . import Segment
from .. import errors, netguard
from ..i18n import T

log = logging.getLogger("tiong.whisper")
SR = 16000
_live: set = set()
_live_lock = threading.Lock()


def _kill(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)                  # eigene Prozessgruppe: nimmt auch Enkel mit
    except (ProcessLookupError, PermissionError):
        pass


def kill_all() -> None:
    """Beendet alle laufenden Erkennungsprozesse sofort. Für das Beenden des Dienstes."""
    with _live_lock:
        procs = list(_live)
    for p in procs:
        _kill(p)


def _wav_bytes(mono16k: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(mono16k, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


class WhisperCpp:
    sample_rate = SR

    def __init__(self, binary: Path, model: Path, threads: int = 4, language: str = "de"):
        self.binary, self.model, self.threads, self.language = Path(binary), Path(model), threads, language

    def available(self) -> bool:
        return self.binary.exists() and self.model.exists()

    def transcribe(self, mono16k: np.ndarray, progress, cancelled, language: str | None = None) -> list[Segment]:
        if not self.available():
            raise errors.model_missing(T("Spracherkennung (whisper.cpp)", "speech recognition (whisper.cpp)"))
        # „-f -“ liest von stdin; zusammen mit -oj schreibt whisper das JSON auf stdout statt in eine Datei.
        cmd = netguard.sandbox_prefix() + ["/usr/bin/nice", "-n", "10", str(self.binary), "-m", str(self.model), "-l", language or self.language, "-t", str(self.threads),
                                           "-f", "-", "-oj", "-np", "-pp", "-sow"]
        if platform.machine() == "x86_64":
            cmd.append("-ng")
        limit = time.monotonic() + max(180.0, 20.0 * len(mono16k) / SR)      # ein hängender Prozess blockiert Tiong nicht ewig
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=netguard.child_env(),
                                cwd="/", start_new_session=True)      # kein preexec_fn: Python-Code zwischen fork und exec kann sich mit Threads verklemmen
        with _live_lock:
            _live.add(proc)
        out, err = bytearray(), bytearray()

        def feed():
            try:
                proc.stdin.write(_wav_bytes(mono16k)); proc.stdin.close()
            except OSError:
                pass

        def drain(pipe, into):
            for chunk in iter(lambda: pipe.read(4096), b""):
                into.extend(chunk)
        threads = [threading.Thread(target=feed, daemon=True), threading.Thread(target=drain, args=(proc.stdout, out), daemon=True),
                   threading.Thread(target=drain, args=(proc.stderr, err), daemon=True)]
        for t in threads: t.start()
        try:
            while proc.poll() is None:
                if cancelled():
                    raise errors.cancelled()
                if time.monotonic() > limit:
                    raise errors.TiongError("erkennung_haengt", T("Die Spracherkennung antwortet nicht mehr und wurde beendet. "
                                          "Die Session wurde nicht verändert. Bitte starte den Auftrag neu.",
                                          "Speech recognition stopped responding and was terminated. The session was not changed. "
                                          "Please start the job again."), 504)
                m = re.findall(rb"progress\s*=\s*(\d+)%", bytes(err[-4000:]))      # stderr: nur Fortschritt, kein Wortlaut (-np)
                if m: progress(min(int(m[-1]) / 100, 0.99))
                time.sleep(0.15)
            for t in threads: t.join(5)
            if proc.returncode != 0:
                log.error("whisper.cpp Fehler %s: %s", proc.returncode, bytes(err[-500:]).decode("utf-8", "replace"))
                raise errors.TiongError("erkennung_fehlgeschlagen", T("Die Spracherkennung ist fehlgeschlagen. Die Session wurde nicht verändert. "
                                      "Bitte versuche es erneut; Einzelheiten stehen im Protokoll.",
                                      "Speech recognition failed. The session was not changed. Please try again; details are in the log."), 500)
            try:
                data = json.loads(bytes(out).decode("utf-8", "replace"))
            except ValueError:
                raise errors.TiongError("erkennung_fehlgeschlagen", T("Die Spracherkennung hat kein lesbares Ergebnis geliefert. "
                                      "Die Session wurde nicht verändert.",
                                      "Speech recognition did not return a readable result. The session was not changed."), 500)
        finally:
            if proc.poll() is None:
                _kill(proc); proc.wait(5)
            with _live_lock:
                _live.discard(proc)
            for p in (proc.stdin, proc.stdout, proc.stderr):
                try: p.close()
                except OSError: pass
            out[:] = b""                                                           # Wortlaut nicht im Puffer stehen lassen
        progress(1.0)
        segs = []
        for s in data.get("transcription", []):
            text = s.get("text", "").strip()
            if text:
                segs.append(Segment(s["offsets"]["from"] / 1000.0, s["offsets"]["to"] / 1000.0, text))
        return segs
