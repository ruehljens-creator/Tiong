"""Chatterbox Multilingual (Resemble AI, MIT) über ONNX Runtime – Stimmumwandlung und Sprachsynthese.

Quellenschutz: Die Quelle wird ausschließlich in Sprach-Tokens zerlegt. Klangfarbe und Sprechermerkmale
kommen nur aus der Referenzstimme. Dass die Referenz nicht die Quelle selbst ist, prüft jobs.py über speaker_similarity().
"""
from __future__ import annotations
import logging, os, platform, re, threading
from pathlib import Path
import numpy as np
from . import Voice
from .. import audio, errors, wavio
from ..i18n import T

log = logging.getLogger("tiong.chatterbox")
SR = 24000
TOKEN = 960                 # Samples je Sprach-Token (25 Tokens pro Sekunde)
MAX_TOKENS = 250            # der Encoder verarbeitet höchstens 10 s am Stück
START, STOP = 6561, 6562


class Chatterbox:
    sample_rate = SR

    def __init__(self, model_dir: Path, threads: int = 4, lm_variant: str = "q4"):
        self.dir, self.threads, self.lm_variant = Path(model_dir), threads, lm_variant
        self._sessions: dict = {}
        self._lock = threading.Lock()
        self._refs: dict = {}
        self._tok = None
        self._separator = None
        self.last_warnings: list[tuple[str, str]] = []      # Hinweise der letzten Synthese (Kennung, Text)

    # --- Stimme freistellen: Trennmodell im selben Prozess, Stimmabdruck aus demselben speech_encoder ---
    @property
    def separator(self):
        if self._separator is None:
            from .separation import Separator
            self._separator = Separator(self.dir.parent / "separation", lambda: self._session("speech_encoder.onnx"), self.threads)
        return self._separator

    def analyze(self, mono16, progress, cancelled) -> dict:
        return self.separator.analyze(mono16, progress, cancelled)

    # --- Editor: Rauschminderung im selben Prozess ---
    @property
    def denoiser(self):
        if getattr(self, "_denoiser", None) is None:
            from .denoise import DFN3
            self._denoiser = DFN3(self.dir.parent / "denoise" / "dfn3", self.threads)
        return self._denoiser

    def denoise(self, mono48):
        return self.denoiser.denoise(mono48)

    def embed(self, mono16):
        return self.separator.embed(mono16)

    def available(self) -> bool:
        need = ["speech_encoder.onnx", "conditional_decoder.onnx", "embed_tokens.onnx", f"language_model_{self.lm_variant}.onnx"]
        return all((self.dir / "onnx" / n).exists() for n in need) and (self.dir / "tokenizer.json").exists()

    def _session(self, name: str):
        with self._lock:
            if name not in self._sessions:
                import onnxruntime as ort
                path = self.dir / "onnx" / name
                if not path.exists():
                    raise errors.model_missing(name)
                so = ort.SessionOptions()
                so.intra_op_num_threads, so.inter_op_num_threads = self.threads, 1
                log.info("lade %s (%s)", path.name, platform.machine())
                self._sessions[name] = ort.InferenceSession(str(path), so, providers=self._providers(name, ort))
            return self._sessions[name]

    def _providers(self, name: str, ort) -> list:
        """Rechenweg je Modell. Standard: CPU. Core ML war auf dem M1 für diese Modelle langsamer oder ließ sich nicht übersetzen; die Option bleibt nur für spätere Versuche. TIONG_COREML nennt die Modelle (ohne .onnx, Komma getrennt, oder „alle“), die auf
        Apple Silicon über Core ML (Grafikchip, Neural Engine) laufen sollen. Core ML übersetzt beim ersten Laden und legt das
        Ergebnis im Zwischenspeicher ab; ohne Erfolg fällt ONNX Runtime für einzelne Knoten auf die CPU zurück."""
        want = os.environ.get("TIONG_COREML", "")
        stem = name.removesuffix(".onnx")
        if platform.machine() != "arm64" or not want or "CoreMLExecutionProvider" not in ort.get_available_providers():
            return ["CPUExecutionProvider"]
        if want != "alle" and stem not in {w.strip() for w in want.split(",")}:
            return ["CPUExecutionProvider"]
        cache = Path.home() / "Library/Caches/Tiong/coreml"           # nie im (signierten, schreibgeschützten) Programmpaket
        cache.mkdir(parents=True, exist_ok=True)
        log.info("Core ML für %s", stem)
        return [("CoreMLExecutionProvider", {"ModelFormat": "MLProgram", "MLComputeUnits": os.environ.get("TIONG_COREML_UNITS", "ALL"),
                                             "ModelCacheDirectory": str(cache)}), "CPUExecutionProvider"]

    def _reference(self, voice: Voice):
        st = Path(voice.path).stat()
        key = (voice.path, st.st_mtime_ns, st.st_size)                   # ausgetauschte Datei = neue Referenz
        if key not in self._refs:
            self._refs.clear()
            x, sr, _ = wavio.read(voice.path)
            ref = audio.resample(audio.to_mono(x), sr, SR)[: 10 * SR]
            cond, tok, xvec, feat = self._session("speech_encoder.onnx").run(None, {"audio_values": ref[None, :].astype(np.float32)})
            self._refs[key] = (cond, tok, xvec, feat, ref)
        return self._refs[key]

    def speaker_similarity(self, mono: np.ndarray, voice: Voice, cancelled=None) -> float:
        """Ähnlichkeit (Kosinus der Sprecher-Einbettung, -1..1) zwischen Quelle und Referenzstimme.

        Dient der Sperre „Original nie als Referenz“ in jobs.py: Sie erkennt denselben Sprecher auch dann, wenn die
        Referenz ein anderer Ausschnitt derselben Aufnahme ist. Geprüft werden bis zu drei Fenster der Quelle.
        """
        xr = self._reference(voice)[2].reshape(-1)
        enc, win, best = self._session("speech_encoder.onnx"), MAX_TOKENS * TOKEN, -1.0
        starts = sorted({0, max(0, (len(mono) - win) // 2), max(0, len(mono) - win)})
        for a in starts:
            seg = mono[a:a + win]
            if len(seg) < SR:                                             # unter 1 s ist der Abdruck nicht belastbar
                continue
            xs = enc.run(None, {"audio_values": seg[None, :].astype(np.float32)})[2].reshape(-1)
            best = max(best, float(xs @ xr / (np.linalg.norm(xs) * np.linalg.norm(xr) + 1e-9)))
        return best

    def _decode(self, tokens: np.ndarray, ref) -> np.ndarray:
        _, ref_tok, xvec, feat, _ = ref
        wav = self._session("conditional_decoder.onnx").run(None, {"speech_tokens": np.concatenate([ref_tok, tokens], axis=1),
                                                                 "speaker_embeddings": xvec, "speaker_features": feat})[0]
        return np.asarray(wav, dtype=np.float32).reshape(-1)

    # --- Weg A ------------------------------------------------------------------------
    def convert(self, mono: np.ndarray, voice: Voice, progress, cancelled) -> np.ndarray:
        """mono: float32 bei 24 kHz. Ergebnis hat exakt dieselbe Länge."""
        ref = self._reference(voice)
        n = len(mono)
        enc = self._session("speech_encoder.onnx")
        out = np.zeros(n, dtype=np.float32)
        parts = audio.split_at_pauses(mono, SR, max_s=MAX_TOKENS * TOKEN / SR, grid=TOKEN)
        for i, (a, b) in enumerate(parts):
            if cancelled():
                raise errors.cancelled()
            seg = mono[a:b]
            want = -(-len(seg) // TOKEN)                                  # aufrunden auf ganze Tokens
            padded = np.zeros(max(want, 25) * TOKEN, dtype=np.float32); padded[:len(seg)] = seg
            _, tok, _, _ = enc.run(None, {"audio_values": padded[None, :]})
            y = self._decode(tok[:, :max(want, 1)], ref)
            if abs(len(y) - max(want, 1) * TOKEN) > 2 * TOKEN:            # Decoder liefert etwas anderes als bestellt: nicht mit Stille kaschieren
                log.error("Decoder-Länge %s statt %s", len(y), want * TOKEN)
                raise errors.TiongError("umwandlung_fehlgeschlagen", T("Die Stimmumwandlung hat ein fehlerhaftes Ergebnis geliefert. "
                                      "Es wurde nichts eingesetzt, die Session wurde nicht verändert. Bitte versuche es erneut.",
                                      "Voice conversion returned a faulty result. Nothing was inserted, the session was not changed. "
                                      "Please try again."), 500)
            y = audio.fit_length(y, len(seg))
            if len(parts) > 1:
                y = audio.fade_edges(y, SR, 4.0)                         # Nahtstellen liegen in Sprechpausen
            out[a:b] = y
            progress((i + 1) / len(parts))
        return out

    # --- Weg B ------------------------------------------------------------------------
    def _tokenizer(self):
        if self._tok is None:
            from tokenizers import Tokenizer
            self._tok = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
        return self._tok

    # Ziehen der Sprach-Token: 0,8 / 0,05 / 0,55 (Originalwerte) brachte Variation, aber hörbare Tonhöhenspitzen (Urteil des
    # hörbare Tonhöhenspitzen); daher ruhiger.
    TEMPERATURE, MIN_P = 0.6, 0.1                       # Vorgaben; Temperatur und Ausdruck kommen aus den Reglern (sampling)

    def _generate(self, text: str, cond, cancelled, max_tokens: int, exaggeration: float = 0.5, seed: int = 0,
                  temperature: float | None = None, min_p: float | None = None, language: str = "de") -> tuple[np.ndarray, bool]:
        """Erzeugt Sprach-Token. Gezogen wird zufällig (Temperatur, min-p) wie im Originalverfahren von Chatterbox; die starre
        Wahl des wahrscheinlichsten Tokens klang gleichförmig und künstlich. Fester Startwert: gleiches Ergebnis bei gleichem Versuch."""
        rng = np.random.default_rng(seed)
        temperature = self.TEMPERATURE if temperature is None else temperature
        min_p = self.MIN_P if min_p is None else min_p
        emb, lm = self._session("embed_tokens.onnx"), self._session(f"language_model_{self.lm_variant}.onnx")
        ids = np.array([self._tokenizer().encode(f"[{language}]" + text).ids], dtype=np.int64)   # Sprachkennzeichen des O-Tons
        pos = np.where(ids >= START, 0, np.arange(ids.shape[1])[None, :] - 1).astype(np.int64)
        ex = np.array([exaggeration], dtype=np.float32)
        ein = {"input_ids": ids, "position_ids": pos, "exaggeration": ex}
        gen = np.array([[START]])
        for i in range(max_tokens):
            if i % 16 == 0 and cancelled():
                raise errors.cancelled()
            x = emb.run(None, ein)[0]
            if i == 0:
                x = np.concatenate((cond, x), axis=1)
                past = {f"past_key_values.{l}.{kv}": np.zeros([1, 16, 0, 64], dtype=np.float32) for l in range(30) for kv in ("key", "value")}
                mask = np.ones((1, x.shape[1]), dtype=np.int64)
            logits, *present = lm.run(None, dict(inputs_embeds=x, attention_mask=mask, **past))
            logits = logits[:, -1, :]
            sc = np.take_along_axis(logits, gen, axis=1)
            np.put_along_axis(logits, gen, np.where(sc < 0, sc * 1.2, sc / 1.2), axis=1)
            z = logits[0].astype(np.float64) / temperature
            z -= z.max()
            pr = np.exp(z); pr /= pr.sum()
            pr[pr < min_p * pr.max()] = 0.0                              # Unwahrscheinliches nie ziehen: weniger Entgleisungen
            pr /= pr.sum()
            nxt = np.array([[rng.choice(len(pr), p=pr)]], dtype=np.int64)
            if nxt.item() == STOP:
                return gen[:, 1:], True
            gen = np.concatenate((gen, nxt), axis=-1)
            ein = {"input_ids": nxt, "position_ids": np.full((1, 1), i + 1, dtype=np.int64), "exaggeration": ex}
            mask = np.concatenate([mask, np.ones((1, 1), dtype=np.int64)], axis=1)
            for j, k in enumerate(past):
                past[k] = present[j]
        return gen[:, 1:], False                                        # Obergrenze erreicht, ohne dass das Modell fertig war

    @staticmethod
    def sampling(style: dict | None) -> tuple[float, float]:
        """Regler → Temperatur und Ausdrucksstärke. Lebendigkeit 0,5 = 0,6 (ruhiger als das Original, ohne Tonhöhenspitzen),
        Bereich 0,3 (fast starr) bis 0,9; Ausdruck 0,5 = 0,5, Bereich 0,3 bis 0,7."""
        st = style or {}
        leb = min(max(float(st.get("lebendigkeit", 0.5)), 0.0), 1.0)
        aus = min(max(float(st.get("ausdruck", 0.5)), 0.0), 1.0)
        return 0.3 + 0.6 * leb, 0.3 + 0.4 * aus

    def synthesize(self, text: str, voice: Voice, progress, cancelled, style: dict | None = None, language: str = "de") -> np.ndarray:
        """Spricht den freigegebenen Text mit der Referenzstimme. Nur Text geht hinein – kein Audio der Quelle."""
        ref = self._reference(voice)
        sentences = split_sentences(text)
        pieces, self.last_warnings = [], []
        temp, exag = self.sampling(style)
        for i, s in enumerate(sentences):
            # Entgleist die Erzeugung (hört nicht auf zu sprechen), bringt ein neuer Versuch mit anderem Startwert und leicht
            # anderer Ausdrucksstärke meist ein sauberes Ergebnis. Die Obergrenze liegt beim gut Doppelten normaler Sprechdauer
            # (25 Token/s, etwa 14 Zeichen/s), damit ein Fehlversuch nicht minutenlang rechnet.
            limit = min(1000, 50 + 4 * len(s))
            for attempt, ex in enumerate((exag, exag - 0.1, exag + 0.05)):
                tokens, complete = self._generate(s, ref[0], cancelled, max_tokens=limit, exaggeration=ex, seed=1000 * attempt + i,
                                                  temperature=temp, language=language)
                if complete and tokens.shape[1]:
                    break
                log.warning("Synthese Satz %s entgleist (Ausdruck %.2f), neuer Versuch", i + 1, ex)
            if not complete or not tokens.shape[1]:                      # nie stillschweigend kürzen oder auslassen
                self.last_warnings.append(("satz_unvollstaendig", T(f"Satz {i + 1} von {len(sentences)} wurde möglicherweise nicht vollständig "
                                           "gesprochen. Bitte höre das Ergebnis an dieser Stelle gegen.",
                                           f"Sentence {i + 1} of {len(sentences)} may not have been spoken completely. Please listen to "
                                           "the result at this point.")))
            if tokens.shape[1]:
                pieces.append(audio.fade_edges(self._decode(tokens, ref), SR, 4.0))
                pieces.append(np.zeros(int(0.22 * SR), dtype=np.float32))
            progress((i + 1) / len(sentences))
        return np.concatenate(pieces[:-1]) if pieces else np.zeros(0, dtype=np.float32)


def split_sentences(text: str, max_chars: int = 260) -> list[str]:
    """Teilt Text in Sätze; überlange Sätze werden an Kommas geteilt."""
    out = []
    for s in re.split(r"(?<=[.!?…])\s+", text.strip()):
        s = s.strip()
        while len(s) > max_chars:
            cut = s.rfind(",", 0, max_chars)
            cut = cut if cut > 40 else s.rfind(" ", 0, max_chars)
            if cut <= 0:
                break
            out.append(s[:cut + 1].strip()); s = s[cut + 1:].strip()
        if s:
            out.append(s)
    return out
