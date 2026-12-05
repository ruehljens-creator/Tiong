"""Übernimmt die ausgewählten Stimmvorlagen als Ersatzstimmen von Tiong (voices/<id>.wav und .json).

Aufruf (Entwicklungsrechner):  backend/.venv/bin/python tools/make_voices.py

Woher die Stimmen kommen: Jede Vorlage hat das Modell Qwen3-TTS-12Hz-1.7B-VoiceDesign (Alibaba, Apache 2.0) aus einer
Textbeschreibung erzeugt (tools/make_hoerproben_qwen.py, Ordner hoerproben/qwen3/). Hinter keiner steht die Aufnahme
eines bestimmten Menschen. Ausgewählt nach Gehör: alle 24 Vorlagen aus qwen3/.

Hier geschieht nur Aufbereitung, keine Klangveränderung: Stille am Rand weg, höchstens 10 Sekunden (mehr liest das
Stimmmodell nicht), geschnitten in einer Sprechpause, gleiche Lautheit, Spitzen höchstens -3 dBFS, 24 kHz mono 16 Bit.
Die Namen nennen bewusst nur das Geschlecht; nummeriert wird von der höchsten zur tiefsten
Stimmlage, damit benachbarte Nummern ähnlich klingen.
"""
import json, pathlib, sys
import numpy as np
REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
from tiong import audio, wavio

SR = 24000
SRC = REPO / "hoerproben" / "qwen3"
OUT = REPO / "voices"
MAX_S, TARGET_DB, PEAK_DB = 10.0, -20.0, -3.0
SOURCE = "Qwen3-TTS-12Hz-1.7B-VoiceDesign (Alibaba, Apache 2.0)"
DESCRIPTION = "Synthetische Stimme, erzeugt aus einer Textbeschreibung. Keine Aufnahme eines bestimmten Menschen."
# Ausgewählte Vorlagen: alle Varianten aus qwen3/, Kinderstimmen ausgenommen.
CHOSEN = sorted(p.stem for p in SRC.glob("*.wav") if p.stem.split("_")[0] in ("frau", "mann"))


def frames_db(x: np.ndarray, n: int) -> np.ndarray:
    k = len(x) // n
    return 20 * np.log10(np.sqrt(np.mean(x[: k * n].reshape(k, n) ** 2, axis=1)) + 1e-9)


def f0(x: np.ndarray, sr: int, lo=60, hi=450) -> float:
    """Mittlere Grundfrequenz per Autokorrelation (wie in make_hoerproben_qwen.py); nur zum Ordnen."""
    n, hop, out = int(0.05 * sr), int(0.01 * sr), []
    thr = 0.15 * np.sqrt(np.mean(x ** 2))
    for a in range(0, len(x) - n, hop):
        s = x[a:a + n] - np.mean(x[a:a + n])
        if np.sqrt(np.mean(s ** 2)) < thr: continue
        ac = np.correlate(s, s, "full")[n - 1:]; ac = ac / (ac[0] + 1e-12)
        l0, l1 = sr // hi, sr // lo
        if ac[l0:l1].max() < 0.5: continue
        k = l0 + int(np.argmax(ac[l0:l1] >= 0.9 * ac[l0:l1].max()))
        while k + 1 < l1 and ac[k + 1] > ac[k]: k += 1
        out.append(sr / k)
    return float(np.median(out)) if out else 0.0


def prepare(x: np.ndarray) -> np.ndarray:
    n = SR // 50                                                     # 20-ms-Rahmen
    db = frames_db(x, n)
    voiced = np.where(db > db.max() - 45)[0]
    a, b = max(0, (voiced[0] - 5) * n), min(len(x), (voiced[-1] + 6) * n)   # 0,1 s Luft vor und nach dem Sprechen
    x = x[a:b]
    if len(x) > MAX_S * SR:                                          # in der leisesten Stelle zwischen 7 und 10 s schneiden
        db = frames_db(x, n)
        lo, hi = int(7 * 50), int(MAX_S * 50) - 1
        cut = (lo + int(np.argmin(db[lo:hi]))) * n + n // 2
        x = x[:cut]
    db = frames_db(x, n)
    active = db[db > db.max() - 30]
    gain = 10 ** ((TARGET_DB - 10 * np.log10(np.mean(10 ** (active / 10)))) / 20)
    x = x * gain
    peak = np.max(np.abs(x))
    if peak > 10 ** (PEAK_DB / 20):
        x = x * 10 ** (PEAK_DB / 20) / peak
    return audio.fade_edges(x.astype(np.float32), SR)


def main():
    if len(CHOSEN) != 24:
        raise SystemExit(f"Erwartet 24 Vorlagen in {SRC}, gefunden {len(CHOSEN)}")
    items = []
    for stem in CHOSEN:
        x, sr, _ = wavio.read(str(SRC / f"{stem}.wav"))
        x = audio.resample(audio.to_mono(x), sr, SR).astype(np.float32)
        items.append((stem, "w" if stem.startswith("frau") else "m", f0(x, SR), prepare(x)))
    for p in list(OUT.glob("*.wav")) + list(OUT.glob("*.json")) + list(OUT.glob("HERKUNFT-*")):
        p.unlink()
    OUT.mkdir(exist_ok=True)
    for gender, word, prefix in (("w", "Weiblich", "weiblich"), ("m", "Männlich", "maennlich")):
        group = sorted((i for i in items if i[1] == gender), key=lambda i: -i[2])
        for nr, (stem, _, pitch, y) in enumerate(group, 1):
            vid = f"{prefix}_{nr:02d}"
            wavio.write(str(OUT / f"{vid}.wav"), y[:, None], SR, "PCM_16")
            (OUT / f"{vid}.json").write_text(json.dumps({
                "name": f"{word} {nr}", "gender": gender, "description": DESCRIPTION,
                "origin": f"Erzeugt mit {SOURCE} aus einer Textbeschreibung (tools/make_hoerproben_qwen.py, Vorlage {stem}); "
                          f"aufbereitet mit tools/make_voices.py (Länge, Lautheit).",
            }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"{vid}: {stem:14s} {len(y) / SR:4.1f} s  F0 {pitch:4.0f} Hz  Spitze {20 * np.log10(np.max(np.abs(y))):5.1f} dBFS")


if __name__ == "__main__":
    main()
