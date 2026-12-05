"""Audio-Conforming: Abtastrate, Länge, Kanäle, Pegelschutz, Fades, Zerlegen an Pausen, Zeitdehnung."""
from __future__ import annotations
from math import gcd
import numpy as np
from scipy.signal import resample_poly


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Hochwertige Abtastratenwandlung (Polyphasen-FIR). x: [frames] oder [frames, channels]."""
    if sr_in == sr_out or len(x) == 0:
        return np.asarray(x, dtype=np.float32)
    g = gcd(sr_in, sr_out)
    return resample_poly(np.asarray(x, dtype=np.float64), sr_out // g, sr_in // g, axis=0).astype(np.float32)


def fit_length(x: np.ndarray, frames: int) -> np.ndarray:
    """Bringt x auf exakt `frames` Samples: am Ende kürzen oder mit Stille auffüllen."""
    if len(x) >= frames:
        return x[:frames]
    pad = np.zeros((frames - len(x),) + x.shape[1:], dtype=x.dtype)
    return np.concatenate([x, pad], axis=0)


def to_mono(x: np.ndarray) -> np.ndarray:
    return x if x.ndim == 1 else x.mean(axis=1)


def to_channels(x: np.ndarray, channels: int) -> np.ndarray:
    """Mono-Ergebnis auf die Kanalzahl der Spur bringen (Stereo = zweimal dasselbe Signal)."""
    m = to_mono(x)
    return m[:, None] if channels == 1 else np.repeat(m[:, None], channels, axis=1)


def fade_edges(x: np.ndarray, sr: int, ms: float = 5.0) -> np.ndarray:
    """Kurze Ein- und Ausblende an den Schnittkanten, damit es nicht knackt."""
    n = min(int(sr * ms / 1000), len(x) // 2)
    if n < 2:
        return x
    y = np.array(x, dtype=np.float32, copy=True)
    ramp = np.sin(np.linspace(0, np.pi / 2, n, dtype=np.float32)) ** 2
    shape = (n,) + (1,) * (y.ndim - 1)
    y[:n] *= ramp.reshape(shape)
    y[-n:] *= ramp[::-1].reshape(shape)
    return y


def active_span(x: np.ndarray, sr: int, ref_rms: float | None = None, rel_db: float = -35.0, pad_ms: float = 40.0) -> tuple[int, int]:
    """Erster und letzter Sample-Index mit Sprache (RMS in 20-ms-Fenstern über einer Schwelle relativ zu ref_rms oder zum
    lautesten Fenster), mit kleinem Rand. Ganz still: (0, len(x))."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    hop = max(int(sr * 0.02), 1)
    n = len(x) // hop
    if n < 1:
        return 0, len(x)
    rms = np.sqrt(np.mean(np.square(x[:n * hop].reshape(n, hop)), axis=1))
    ref = ref_rms if ref_rms is not None else float(rms.max())
    on = np.nonzero(rms > ref * 10 ** (rel_db / 20))[0]
    if ref <= 1e-6 or not len(on):
        return 0, len(x)
    pad = int(sr * pad_ms / 1000)
    return max(on[0] * hop - pad, 0), min((on[-1] + 1) * hop + pad, len(x))


def loudest_rms(x: np.ndarray, sr: int) -> float:
    """RMS des lautesten 20-ms-Fensters."""
    x = np.asarray(x, dtype=np.float32)
    hop = max(int(sr * 0.02), 1); n = len(x) // hop
    return float(np.sqrt(np.mean(np.square(x[:n * hop].reshape(n, hop)), axis=1)).max()) if n else 0.0


def peak_guard(x: np.ndarray, ceiling_db: float = -1.0) -> tuple[np.ndarray, float]:
    """Spitzenpegel-Schutz: senkt das ganze Signal ab, wenn es über der Grenze liegt. Rückgabe: (Signal, Absenkung in dB)."""
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    ceiling = 10 ** (ceiling_db / 20)
    if peak <= ceiling or peak == 0.0:
        return x, 0.0
    return (x * (ceiling / peak)).astype(np.float32), 20 * np.log10(ceiling / peak)


def match_level(x: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Gleicht die mittlere Lautheit (RMS) des Ergebnisses an das Original an."""
    rx, rr = float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0, float(np.sqrt(np.mean(np.square(reference)))) if len(reference) else 0.0
    if rx < 1e-6 or rr < 1e-6:
        return x
    return (x * min(rr / rx, 8.0)).astype(np.float32)


def split_at_pauses(x: np.ndarray, sr: int, max_s: float, grid: int = 1, search_s: float = 3.0, min_s: float = 1.0) -> list[tuple[int, int]]:
    """Zerlegt ein Mono-Signal in Abschnitte von höchstens max_s Sekunden.

    Geschnitten wird an der leisesten Stelle im letzten `search_s`-Fenster vor der Grenze, damit möglichst
    in einer Sprechpause getrennt wird. Schnittpunkte liegen auf einem Raster von `grid` Samples.
    Rückgabe: Liste (start, ende) – lückenlos und überlappungsfrei.
    """
    n, maxn, minn = len(x), int(max_s * sr) // grid * grid, int(min_s * sr)
    cuts, start = [], 0
    win = max(grid, int(0.02 * sr))
    while n - start > maxn:
        lo = max(start + minn, start + maxn - int(search_s * sr))
        hi = start + maxn
        cands = np.arange((lo - start + grid - 1) // grid * grid + start, hi + 1, grid)
        seg = np.abs(x[lo - win:hi + win].astype(np.float64))
        csum = np.concatenate([[0.0], np.cumsum(seg)])
        idx = cands - (lo - win)
        energy = csum[np.minimum(idx + win, len(seg))] - csum[np.maximum(idx - win, 0)]
        cut = int(cands[int(np.argmin(energy))])
        if n - cut < minn:                      # kein Mini-Rest: letzten Abschnitt früher teilen
            cut = start + ((n - start) // 2) // grid * grid
        cuts.append((start, cut)); start = cut
    cuts.append((start, n))
    return cuts


def time_stretch(x: np.ndarray, factor: float, sr: int) -> np.ndarray:
    """Zeitdehnung ohne Tonhöhenänderung (WSOLA). factor > 1 macht länger, < 1 kürzer. Eigene Umsetzung, keine GPL-Bibliothek."""
    x = np.asarray(x, dtype=np.float32)
    if abs(factor - 1.0) < 1e-4 or len(x) < sr // 10:
        return x
    win = int(sr * 0.030) // 2 * 2
    hop_out, tol = win // 2, int(sr * 0.010)
    hop_in = hop_out / factor
    w = np.hanning(win + 1)[:win].astype(np.float32)
    n_out = int(round(len(x) * factor))
    out = np.zeros(n_out + win, dtype=np.float32); norm = np.zeros(n_out + win, dtype=np.float32)
    xp = np.concatenate([np.zeros(tol, np.float32), x, np.zeros(win + 2 * tol, np.float32)])
    prev = None; k = 0
    while k * hop_out < n_out:
        ideal = int(round(k * hop_in)) + tol
        if prev is None:
            pos = ideal
        else:
            target = xp[prev + hop_out:prev + hop_out + win]        # natürliche Fortsetzung des letzten Fensters
            lo = ideal - tol
            region = xp[lo:lo + win + 2 * tol]
            corr = np.correlate(region, target, mode="valid")
            pos = lo + int(np.argmax(corr))
        if pos + win > len(xp):
            break
        o = k * hop_out
        out[o:o + win] += xp[pos:pos + win] * w; norm[o:o + win] += w
        prev = pos; k += 1
    norm[norm < 1e-3] = 1.0
    return (out / norm)[:n_out]

