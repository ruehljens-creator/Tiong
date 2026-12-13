"""Weg B: Länge der Synthese gegenüber der Selektion.

natural(): Abschnitte in Sprechlänge der Ersatzstimme, Pausen wie im Original.
align(): Tempo wie das Original, jeder Satz möglichst unter seinem Original, samplegenau so lang wie die Stelle.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from . import audio
from .i18n import language


def sekunden(s: float) -> str:
    """Zeitangabe zum Vorlesen, Einheit ausgeschrieben: deutsch mit Komma, englisch mit Punkt."""
    if language() == "en":
        return f"{abs(s):.1f} seconds"
    return f"{abs(s):.1f}".replace(".", ",") + " Sekunden"


@dataclass
class Aligned:
    audio: np.ndarray
    tempo: float            # gemeinsamer Tempofaktor (> 1 langsamer als die Ersatzstimme natürlich spricht)
    factors: list           # Faktor je Abschnitt (0 = stumm), höchstens ±spread um tempo
    offsets: list           # Versatz je Abschnitt gegenüber dem Original in Sekunden (+ = später)
    squeeze: float          # zusätzliche gleichmäßige Stauchung am Schluss, damit nichts über die Stelle hinausragt (1 = keine)


def align(pieces: list, sr: int, frames: int, spread: float = 0.08, min_gap: float = 0.08,
          tempo_min: float = 0.75, tempo_max: float = 1.33) -> Aligned:
    """So lang wie die markierte Stelle und möglichst unter dem Original (5.12.2026).

    1. Gemeinsames Tempo: Die Ersatzstimme spricht so schnell wie die Person im Original (gewichteter Median je Satz, begrenzt).
    2. Je Abschnitt darf das Tempo nur wenig (±spread) davon abweichen, um die Dauer des Originalsatzes zu treffen; so gibt es
       keine extremen Sprünge zwischen Sätzen.
    3. Jeder Abschnitt beginnt an seinem Anfang im Original, frühestens min_gap nach dem vorigen. Ist er nicht mehr rechtzeitig,
       rückt er nach; die Pausen danach fangen das wieder auf.
    4. Ragt das Ganze dann über die Stelle hinaus, wird es gleichmäßig gestaucht; der Rest bis zum Ende bleibt still.
    pieces: [(start_s, end_s, audio)], Zeiten relativ zur Stelle, Audio ohne Stille an den Rändern.
    """
    spoken = [(i, a, b, np.asarray(x, dtype=np.float32)) for i, (a, b, x) in enumerate(pieces) if len(x)]
    factors, offsets = [0.0] * len(pieces), [0.0] * len(pieces)
    if not spoken:
        return Aligned(np.zeros(frames, np.float32), 1.0, factors, offsets, 1.0)
    # Gemeinsames Tempo robust: gewichteter Median der Verhältnisse je Satz, damit ein einzelner Ausreißer (etwa eine entgleiste
    # Synthese) nicht alle anderen Sätze mitreißt; begrenzt auf ein Tempo, das noch natürlich klingt.
    ratios = sorted(((b - a) * sr / len(x), b - a) for _, a, b, x in spoken if b - a > 0.2)
    tempo = 1.0
    if ratios:
        half, acc = sum(w for _, w in ratios) / 2, 0.0
        for r, w in ratios:
            acc += w
            if acc >= half:
                tempo = r
                break
    tempo = min(max(tempo, tempo_min), tempo_max)
    parts, pos = [], 0
    for k, (i, a, b, x) in enumerate(spoken):
        f = tempo
        if b - a > 0.2:
            f = min(max((b - a) * sr / len(x), tempo * (1 - spread)), tempo * (1 + spread))
        y = audio.fade_edges(audio.time_stretch(x, f, sr), sr)
        start = max(int(round(a * sr)), pos + (int(min_gap * sr) if k else 0))
        parts.append((start, y))
        pos = start + len(y)
        factors[i], offsets[i] = round(float(f), 3), round(start / sr - a, 3)
    out = np.zeros(max(pos, frames), np.float32)
    for start, y in parts:
        out[start:start + len(y)] += y
    squeeze = 1.0
    if pos > frames:
        squeeze = frames / pos
        out = audio.time_stretch(out[:pos], squeeze, sr)
    return Aligned(audio.fit_length(out, frames), round(float(tempo), 3), factors, offsets, round(float(squeeze), 3))


def natural(pieces: list, sr: int, frames: int) -> np.ndarray:
    """Natürliche Sprechlänge: nichts gedehnt. Vor dem ersten Abschnitt, zwischen den Abschnitten und nach dem letzten
    bleiben die Pausen des Originals erhalten (zwischen zwei Abschnitten mindestens 0,1 s). Die Länge des Ergebnisses
    ergibt sich aus der Sprechdauer der Ersatzstimme."""
    parts, prev_end = [], 0.0
    spoken = [(a, b, np.asarray(x, dtype=np.float32)) for a, b, x in pieces if len(x)]
    for i, (a, b, x) in enumerate(spoken):
        gap = max(a - prev_end, 0.0 if i == 0 else 0.1)
        parts += [np.zeros(int(round(gap * sr)), np.float32), audio.fade_edges(x, sr)]
        prev_end = b
    if spoken:
        parts.append(np.zeros(max(frames - int(round(prev_end * sr)), 0), np.float32))
    return np.concatenate(parts) if parts else np.zeros(frames, np.float32)
