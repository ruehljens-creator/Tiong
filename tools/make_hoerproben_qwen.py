"""Hörproben mit Qwen3-TTS VoiceDesign (Apache 2.0): je Stimmtyp mehrere Varianten, trocken und neutral.

Nur Entwicklungswerkzeug, kein Teil von Tiong. Läuft mit spikes/.venv-qwen, ohne Netz:
    sandbox-exec -p '(version 1)(allow default)(deny network*)' spikes/.venv-qwen/bin/python tools/make_hoerproben_qwen.py [Kennung ...]
"""
import os, sys, time
os.environ["HF_HUB_OFFLINE"] = "1"; os.environ["TRANSFORMERS_OFFLINE"] = "1"
from pathlib import Path
import numpy as np, soundfile as sf, torch
from qwen_tts import Qwen3TTSModel

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hoerproben" / "qwen3"
# STYLE=gespraech: Hörurteil 4.12.2026 „Sprachrhythmik noch etwas zu maschinell“. Gesprochene statt geschriebener Sprache
# und eine Beschreibung, die spontanes Sprechen mit natürlichen Pausen verlangt.
STYLE = os.environ.get("STYLE", "")
if STYLE == "gespraech":
    OUT = ROOT / "hoerproben" / "qwen3_gespraech"
TEXT = ("Ich wohne seit vielen Jahren in dieser Straße. Morgens ist es hier meistens ruhig, "
        "erst gegen Mittag kommen die Leute aus den Büros und setzen sich in die Sonne.")
DRY = ("Dry studio recording, very close to the microphone in an acoustically treated voice booth: no room sound, no reverb, "
       "no background noise. Standard High German without dialect, calm and natural pace, matter-of-fact conversational tone, not like an advert.")
# Hörurteil 4.12.2026: Die jungen Stimmen der Varianten 1-3 ("bright", "light") klangen wie in der Tonhöhe verschoben; ab Variante 4
# stehen sie ohne "hell" und mit engerem Bereich nach oben. Kinderstimmen waren unbrauchbar und sind gestrichen.
# Beschreibung auf Englisch: Mit deutscher Beschreibung kamen "Frau, 45" und "ältere Frau" mehrfach als Männerstimme heraus.
# Dazu je Typ der erlaubte Bereich der mittleren Grundfrequenz in Hz; was daneben liegt, wird verworfen und neu erzeugt.
TYPES = {
    "frau_jung":   ("Female voice. A woman of about 28. A natural adult voice at a relaxed medium pitch, warm and full, with chest resonance, grounded and unforced.", 170, 225),
    "frau_mittel": ("Female voice. A woman of about 45 with a warm, medium-pitched, calm and confident voice.", 160, 230),
    "frau_aelter": ("Female voice. An elderly woman of about 70 with a mature, slightly husky, composed voice.", 145, 215),
    "mann_jung":   ("Male voice. A man of about 28. A natural adult voice at a relaxed medium pitch, warm and full, with chest resonance, grounded and unforced.", 100, 140),
    "mann_mittel": ("Male voice. A man of about 45 with a sonorous, medium to low, calm and confident voice.", 80, 130),
    "mann_aelter": ("Male voice. An elderly man of about 70 with a deep, mature, slightly rough, composed voice.", 70, 130),
}
if STYLE == "gespraech":
    TEXT = ("Also, ich wohn ja schon ewig hier in der Straße. Morgens ist es eigentlich ruhig. "
            "So gegen Mittag kommen dann die Leute aus den Büros, und die setzen sich raus in die Sonne.")
    DRY = ("Dry studio recording, close to the microphone in an acoustically treated booth: no room sound, no reverb, no background noise. "
           "Standard German without dialect. Spontaneous, relaxed everyday speech as in a street interview, not read aloud: "
           "natural uneven rhythm, small hesitations and short thinking pauses, words sometimes run together, varied pace, unpolished.")
VARIANTS = int(os.environ.get("VARIANTS", "3"))
FIRST = int(os.environ.get("FIRST", "1"))       # Nummer der ersten Variante

def f0(x, sr, lo=60, hi=450):
    """Mittlere Grundfrequenz per Autokorrelation; nimmt die kleinste Verzögerung nahe am Maximum (gegen Oktavfehler)."""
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


def main():
    want = sys.argv[1:] or list(TYPES)
    torch.set_num_threads(int(os.environ.get("THREADS", "8")))
    model = Qwen3TTSModel.from_pretrained(str(ROOT / "spikes/models/Qwen3-TTS-12Hz-1.7B-VoiceDesign"), device_map="cpu", dtype=torch.float32)
    OUT.mkdir(parents=True, exist_ok=True)
    for key in want:
        desc, lo, hi = TYPES[key]
        for n in range(FIRST, FIRST + VARIANTS):
            dst = OUT / f"{key}_{n}.wav"
            if dst.exists(): continue
            for attempt in range(8):
                torch.manual_seed(100000 * (list(TYPES).index(key) + 1) + 100 * n + attempt)
                t = time.time()
                wavs, sr = model.generate_voice_design(text=TEXT, language="German", instruct=f"{desc} {DRY}", max_new_tokens=2048)
                w = np.asarray(wavs[0], dtype=np.float32)
                pitch, dur = f0(w, sr), len(w) / sr
                ok = lo <= pitch <= hi and 8.0 <= dur <= 14.0
                print(f"{dst.name} Versuch {attempt + 1}: {dur:.1f} s Ton, F0 {pitch:.0f} Hz, {time.time()-t:.0f} s Rechenzeit -> {'genommen' if ok else 'verworfen'}", flush=True)
                if ok:
                    sf.write(dst, w, sr, subtype="PCM_24"); break

if __name__ == "__main__":
    main()
