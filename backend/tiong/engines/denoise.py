"""Rauschminderung für den Editor: DeepFilterNet3 über ONNX Runtime.

Die Signalverarbeitung (Vorbis-Fenster, ERB-Merkmale, Normierung, Deep Filter) ist nach libDF/pyDF v0.5.6 in numpy
nachgebaut; der Rust-Code wurde nur gelesen (DECISIONS „Expertenmodus: Spikes“). Kein Netzwerkcode.
Läuft im Rechenprozess (engines/worker.py), aufgerufen über Chatterbox.denoise().
"""
from __future__ import annotations
import logging
from pathlib import Path
import numpy as np
from .. import errors

log = logging.getLogger("tiong.denoise")
SR, NFFT, HOP, NB_ERB, NB_DF, ORDER, LOOK, CONV_LOOK = 48000, 960, 480, 32, 96, 5, 2, 2
ALPHA = 0.99                                    # exp(-HOP/SR / tau=1 s), auf 3 Stellen gerundet wie im Original


def erb_widths(sr=SR, nfft=NFFT, nb=NB_ERB, min_nb=2):
    f2e = lambda f: 9.265 * np.log1p(f / (24.7 * 9.265))
    e2f = lambda e: 24.7 * 9.265 * (np.exp(e / 9.265) - 1)
    fw, lo, hi = sr / nfft, f2e(0.0), f2e(sr / 2)
    step, prev, over, w = (hi - lo) / nb, 0, 0, []
    for i in range(1, nb + 1):
        fb = int(round(e2f(lo + i * step) / fw))
        n = fb - prev - over
        if n < min_nb:
            over, n = min_nb - n, min_nb
        else:
            over = 0
        w.append(n); prev = fb
    w[-1] += 1
    w[-1] -= sum(w) - (nfft // 2 + 1)
    return np.array(w)


WIN = np.sin(0.5 * np.pi * np.sin(np.pi * (np.arange(NFFT) + 0.5) / NFFT) ** 2).astype(np.float32)   # Vorbis-Fenster
WNORM = 1.0 / (NFFT ** 2 / (2 * HOP))


def analysis(x):
    """Wie frame_analysis in libDF: je Block HOP Samples, Fenster über vorigen und neuen Block."""
    n = len(x) // HOP
    fr = np.concatenate([np.zeros(HOP, np.float32), x[:n * HOP]])
    idx = np.arange(n)[:, None] * HOP + np.arange(NFFT)[None, :]
    return (np.fft.rfft(fr[idx] * WIN, axis=1) * WNORM).astype(np.complex64)


def synthesis(X):
    y = np.fft.irfft(X, n=NFFT, axis=1) * NFFT * WIN
    out = np.zeros((len(X) + 1) * HOP, np.float32)
    for t in range(len(X)):
        out[t * HOP:t * HOP + NFFT] += y[t]
    return out[:len(X) * HOP]


class DFN3:
    """Rauschminderung DeepFilterNet3 (Hendrik Schröter, MIT/Apache-2.0). Modell: models/denoise/dfn3/{enc,erb_dec,df_dec}.onnx."""
    FILES = ("enc.onnx", "erb_dec.onnx", "df_dec.onnx")

    def __init__(self, model_dir: Path, threads: int = 4):
        self.dir, self.threads = Path(model_dir), threads
        self._s = None
        self.w = erb_widths(); self.band = np.repeat(np.arange(NB_ERB), self.w)

    def available(self) -> bool:
        return all((self.dir / f).exists() for f in self.FILES)

    def _load(self):
        if self._s is None:
            import onnxruntime as ort
            if not self.available():
                raise errors.model_missing("DeepFilterNet3")
            o = ort.SessionOptions(); o.intra_op_num_threads = self.threads; o.inter_op_num_threads = 1
            s = lambda f: ort.InferenceSession(str(self.dir / f), o, providers=["CPUExecutionProvider"])
            self._s = tuple(s(f) for f in self.FILES)
            log.info("Rauschminderung geladen")
        return self._s

    def features(self, X):
        T = len(X)
        P = np.abs(X) ** 2
        erb = np.stack([P[:, self.band == b].mean(1) for b in range(NB_ERB)], 1)
        erb = 10 * np.log10(erb + 1e-10)
        s = np.linspace(-60, -90, NB_ERB, dtype=np.float32); fe = np.empty_like(erb)
        for t in range(T):
            s = erb[t] * (1 - ALPHA) + s * ALPHA; fe[t] = (erb[t] - s) / 40
        u = np.linspace(0.001, 0.0001, NB_DF, dtype=np.float32); fs = np.empty((T, NB_DF), np.complex64)
        for t in range(T):
            u = np.abs(X[t, :NB_DF]) * (1 - ALPHA) + u * ALPHA; fs[t] = X[t, :NB_DF] / np.sqrt(u)
        return fe.astype(np.float32), fs

    def denoise(self, x: np.ndarray) -> np.ndarray:
        """x: Mono 48 kHz → entrauscht, gleich lang. Lange Stellen in Stücken von 30 s mit 1 s Überblendung (Speicher)."""
        n, step, ov = len(x), 30 * SR, SR
        if n <= step + ov:
            return self(x)[0]
        out, wsum = np.zeros(n, np.float32), np.zeros(n, np.float32)
        for a in range(0, n, step):
            b = min(n, a + step + ov); seg = self(x[max(0, a - ov):b])[0][a - max(0, a - ov):]
            w = np.ones(len(seg), np.float32)
            if a > 0: w[:ov] = np.linspace(0, 1, ov, dtype=np.float32)
            if b < n: w[-ov:] = np.linspace(1, 0, ov, dtype=np.float32)
            out[a:a + len(seg)] += seg * w; wsum[a:a + len(seg)] += w
            if b >= n: break
        return out / np.maximum(wsum, 1e-6)

    def __call__(self, x, atten_db=None):
        """x: Mono 48 kHz. Gibt das entrauschte Signal (gleich lang) und die geschätzte lokale SNR je 10 ms zurück."""
        n0 = len(x)
        x = np.concatenate([x.astype(np.float32), np.zeros(NFFT + HOP, np.float32)])
        X = analysis(x); T = len(X)
        fe, fs = self.features(X)
        sh = lambda a: np.concatenate([a[CONV_LOOK:], np.zeros((CONV_LOOK,) + a.shape[1:], a.dtype)])   # pad_feat
        fe, fs = sh(fe), sh(fs)
        feat_erb = fe[None, None]; feat_spec = np.stack([fs.real, fs.imag])[None].astype(np.float32)
        enc, erb_dec, df_dec = self._load()
        e0, e1, e2, e3, emb, c0, lsnr = enc.run(None, {"feat_erb": feat_erb, "feat_spec": feat_spec})
        m = erb_dec.run(None, {"emb": emb, "e3": e3, "e2": e2, "e1": e1, "e0": e0})[0][0, 0]     # (T, 32)
        coefs = df_dec.run(None, {"emb": emb, "c0": c0})[0][0]                                    # (T, 96, 10)
        Y = X * m[:, self.band]
        c = coefs.reshape(T, NB_DF, ORDER, 2); c = c[..., 0] + 1j * c[..., 1]                           # (T, F, N)
        Xp = np.concatenate([np.zeros((ORDER - 1 - LOOK, NB_DF), X.dtype), X[:, :NB_DF], np.zeros((LOOK, NB_DF), X.dtype)])
        Y[:, :NB_DF] = sum(Xp[k:k + T] * c[:, :, k] for k in range(ORDER))
        if atten_db is not None:                                                     # Höchstdämpfung: Rest der Mischung beimischen
            lim = 10 ** (-abs(atten_db) / 20); Y = X * lim + Y * (1 - lim)
        y = synthesis(Y)
        d = NFFT - HOP
        return y[d:d + n0], lsnr[0, :, 0]
