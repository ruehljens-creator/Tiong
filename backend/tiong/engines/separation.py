"""Rechenwerk für „Stimme freistellen“: wer spricht wann, wessen Stimme ist es, und was gehört in Überlappungen zu wem.

Drei Modelle, alle über ONNX Runtime, alle lokal:
- Sprecher-Segmentierung (pyannote segmentation 3.0, MIT): je 10-Sekunden-Fenster bis zu drei Sprecher mit ihrer Sprechzeit,
  auch wenn sie gleichzeitig sprechen.
- Stimmabdruck (speech_encoder von Chatterbox, MIT): ordnet die Sprecher der Fenster einer Person zu.
- Stimmentrennung (TIGER-speech, Gewichte Apache-2.0, Code MIT): trennt nur die Stellen, an denen zwei gleichzeitig sprechen.
  Das Modell rechnet auf dem Spektrum; Hin- und Rücktransformation macht numpy, damit das ONNX-Modell ohne STFT auskommt.

Wo nur eine Person spricht, wird nichts getrennt – dort gehört der Ton ganz ihr. Das hält den Klang unversehrt und spart
den größten Teil der Rechenzeit. Welche Person die Zielperson ist, entscheidet extract.py; hier wird nur gemessen.
Gerechnet wird im Rechenprozess (worker.py), ohne Netz, ohne Dateien.
"""
from __future__ import annotations
import logging, threading
from pathlib import Path
import numpy as np
from .. import audio, errors

log = logging.getLogger("tiong.separation")
SR = 16000
EMB_SR = 24000                                  # Rate des speech_encoder
SEG_MODEL, SEP_MODEL = "segmentation-3.0.onnx", "tiger-speech-16k-6s.onnx"
SEG_WIN, SEG_HOP = 10 * SR, 5 * SR              # Fenster der Segmentierung
STEP, FIELD = 270, 991                          # ein Bild der Segmentierung: alle 270 Samples, 991 Samples breit
SEG_FRAMES = 589
SEP_WIN = 6 * SR                                # festes Fenster des Trennmodells
SEP_STRIDE = 5 * SR                             # Abstand der Fenster: 1 s Überdeckung zum Überblenden
SEP_FFT, SEP_HOP = 640, 160                     # Spektrum des Trennmodells: 40 ms breit, alle 10 ms
_HANN = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(SEP_FFT) / SEP_FFT)).astype(np.float32)
# Klassen der Segmentierung („Powerset“): niemand, 1, 2, 3, 1+2, 1+3, 2+3
_POWERSET = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 1, 1]], np.uint8)
MIN_PIECE_S, MAX_PIECE_S = 1.0, 3.0             # ein Redebeitrag wird in Stücke dieser Länge geteilt; jedes bekommt einen Stimmabdruck
EMB_DIM = 192


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Zusammenhängende Abschnitte, in denen mask wahr ist: [(Anfang, Ende), …] in Bildern."""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


class Separator:
    sample_rate = SR

    def __init__(self, model_dir: Path, encoder, threads: int = 4):
        """encoder: liefert die ONNX-Sitzung des speech_encoder (dieselbe, die Chatterbox benutzt – das Modell wird nur einmal geladen)."""
        self.dir, self._encoder, self.threads = Path(model_dir), encoder, threads
        self._sessions: dict = {}
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (self.dir / SEG_MODEL).exists() and (self.dir / SEP_MODEL).exists()

    def _session(self, name: str):
        with self._lock:
            if name not in self._sessions:
                import onnxruntime as ort
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = self.threads
                opts.log_severity_level = 3
                self._sessions[name] = ort.InferenceSession(str(self.dir / name), opts, providers=["CPUExecutionProvider"])
            return self._sessions[name]

    def embed(self, mono16: np.ndarray) -> np.ndarray:
        """Stimmabdruck (Länge 1) eines Ausschnitts; bis zu 10 s aus der Mitte. Zu kurz oder still: Nullvektor."""
        x = np.asarray(mono16, np.float32)
        if len(x) < SR // 2 or float(np.max(np.abs(x))) < 1e-4:
            return np.zeros(EMB_DIM, np.float32)
        if len(x) > 10 * SR:
            a = (len(x) - 10 * SR) // 2; x = x[a:a + 10 * SR]
        v = self._encoder().run(None, {"audio_values": audio.resample(x, SR, EMB_SR)[None, :].astype(np.float32)})[2].reshape(-1)
        return (v / (np.linalg.norm(v) + 1e-9)).astype(np.float32)

    def _segment(self, win: np.ndarray) -> np.ndarray:
        """Ein 10-s-Fenster → (Bilder, 3): 1, wo der jeweilige Sprecher des Fensters spricht."""
        y = self._session(SEG_MODEL).run(None, {"x": win[None, None, :]})[0][0]
        return _POWERSET[np.argmax(y, axis=1)]

    def _separate(self, seg: np.ndarray) -> np.ndarray:
        """Ein 6-s-Fenster → zwei Teilstimmen, die zusammen wieder die Mischung ergeben."""
        half = SEP_FFT // 2
        fr = np.lib.stride_tricks.sliding_window_view(np.pad(seg, half, mode="reflect"), SEP_FFT)[::SEP_HOP]
        spec = np.fft.rfft(fr * _HANN, axis=1).T                                      # (Frequenzen, Bilder)
        y = self._session(SEP_MODEL).run(None, {"x": np.stack([spec.real, spec.imag])[None].astype(np.float32)})[0][0]
        re, im = y[0], y[1]                                                           # je (2 Stimmen, Frequenzen, Bilder)
        re = re - (re.sum(0) - 1.0) / 2; im = im - im.sum(0) / 2                      # die Masken beider Stimmen ergeben zusammen 1
        est = spec[None] * (re + 1j * im)
        out = np.zeros((2, SEP_HOP * (est.shape[2] - 1) + SEP_FFT), np.float32); norm = np.zeros(out.shape[1], np.float32)
        frames = np.fft.irfft(np.swapaxes(est, 1, 2), SEP_FFT, axis=2).astype(np.float32) * _HANN
        for t in range(frames.shape[1]):
            out[:, t * SEP_HOP:t * SEP_HOP + SEP_FFT] += frames[:, t]; norm[t * SEP_HOP:t * SEP_HOP + SEP_FFT] += _HANN ** 2
        return (out / np.maximum(norm, 1e-8))[:, half:half + SEP_WIN]

    def analyze(self, mono16: np.ndarray, progress, cancelled) -> dict:
        """Misst die Stelle aus. Ergebnis (für extract.Analysis), alles im Speicher:

        act (Fenster, Bilder, 3): Sprechzeiten der bis zu drei Sprecher je Fenster · win_frames: erstes Bild je Fenster ·
        pieces (n, 4): Stücke, in denen ein Sprecher allein spricht (Fenster, Sprecher, erstes Bild, Bild nach dem letzten) ·
        piece_emb (n, D): ihr Stimmabdruck · chunk_starts, chunks (m, 2, W), chunk_emb: die getrennten Fenster (alle mit Sprache) ·
        frames: Länge bei 16 kHz. Stücke statt ganzer Sprecher, weil die Segmentierung ähnliche Stimmen manchmal zu einem
        Sprecher zusammenlegt – der Abdruck je Stück deckt das auf.
        """
        x = np.asarray(mono16, np.float32)
        n = len(x)
        pad = (-(n - SEG_WIN) % SEG_HOP) if n > SEG_WIN else SEG_WIN - n
        xp = np.concatenate([x, np.zeros(pad, np.float32)])
        starts = list(range(0, len(xp) - SEG_WIN + 1, SEG_HOP))
        act = np.zeros((len(starts), SEG_FRAMES, 3), np.uint8)
        pieces, piece_emb = [], []
        total = int(np.ceil(len(xp) / STEP)) + 1
        count = np.zeros(total, np.float32); cover = np.zeros(total, np.float32)
        for w, a in enumerate(starts):
            if cancelled():
                raise errors.cancelled()
            win = xp[a:a + SEG_WIN]
            if float(np.sqrt(np.mean(win ** 2))) > 1e-4:
                act[w] = A = self._segment(win)
                alone = A.sum(1) == 1
                lo, hi = int(MIN_PIECE_S * SR / STEP), int(MAX_PIECE_S * SR / STEP)
                for l in range(3):
                    for i, j in _runs((A[:, l] == 1) & alone):
                        k = max(1, int(np.ceil((j - i) / hi)))            # lange Beiträge in gleich lange Stücke
                        edges = np.linspace(i, j, k + 1).astype(int)
                        for f0, f1 in zip(edges[:-1], edges[1:]):
                            if f1 - f0 >= lo:
                                e = self.embed(win[f0 * STEP:min(f1 * STEP + FIELD - STEP, SEG_WIN)])
                                if np.any(e):
                                    pieces.append((w, l, f0, f1)); piece_emb.append(e)
                g0 = int(round(a / STEP))
                count[g0:g0 + SEG_FRAMES] += A.sum(1); cover[g0:g0 + SEG_FRAMES] += 1
            progress(0.3 * (w + 1) / len(starts))
        # Getrennt wird überall, wo gesprochen wird – nicht nur dort, wo die Segmentierung zwei Stimmen meldet: Spricht jemand
        # durchgehend über eine andere Person (Übersetzer, Reporter), hält die Segmentierung beide oft für eine. Das Trennmodell
        # deckt das auf (extract.veiled). Fenster zu 6 s im Abstand von 5 s; Fenster ohne Sprache werden übersprungen.
        speech = (count / np.maximum(cover, 1)) >= 0.5
        chunk_starts = []
        for a in range(0, n, SEP_STRIDE):
            a = int(min(a, len(xp) - SEP_WIN))
            if speech[a // STEP:(a + SEP_WIN) // STEP].sum() * STEP >= SR // 2:
                chunk_starts.append(a)
        chunk_starts = sorted(set(chunk_starts))
        chunks = np.zeros((len(chunk_starts), 2, SEP_WIN), np.float16); chunk_emb = np.zeros((len(chunk_starts), 2, EMB_DIM), np.float32)
        for c, a in enumerate(chunk_starts):
            if cancelled():
                raise errors.cancelled()
            s = self._separate(xp[a:a + SEP_WIN])
            chunks[c] = s.astype(np.float16)
            for k in range(2):
                chunk_emb[c, k] = self.embed(s[k])
            progress(0.3 + 0.7 * (c + 1) / len(chunk_starts))
        progress(1.0)
        return {"act": act, "win_frames": np.array([int(round(a / STEP)) for a in starts]),
                "pieces": np.array(pieces, np.int32).reshape(-1, 4), "piece_emb": np.array(piece_emb, np.float32).reshape(-1, EMB_DIM),
                "chunk_starts": np.array(chunk_starts, np.int64), "chunks": chunks, "chunk_emb": chunk_emb, "frames": n}
