"""Expertenmodus: Bearbeitung einer Stelle im Arbeitsspeicher (DECISIONS „Expertenmodus: Spikes“).

Ebenen sind Masken über dem Spektrum des Originals (STFT-Raster wie beim Freistellen, rund 40 ms Fenster, ¼ Vorschub):
„Geräusch“ (was die Rauschminderung entfernt), „Stimme 1…n“ (Anteil jeder erkannten Person an der Sprache) und „Rest“
(Sprache, die keiner Person sicher gehört: Überlappung, Raum). Die Ebenen ergeben zusammen genau das Original.

Bearbeitungen sind eine Liste von Operationen; Rückgängig und Wiederholen verschieben nur das Ende der Liste. Gerendert
wird aus dem Original: Wo keine Operation wirkt, wird das Original **bitgleich** übernommen; nur bearbeitete Abschnitte
werden neu gerechnet und mit kurzer Überblendung eingesetzt.

Operationen (Zeiten in Sekunden ab Beginn der Bearbeitung, also samt vorderem Überhang; Pegel in Dezibel):
- gain:     Ebene (oder "alle") im Bereich t0..t1, optional nur f0..f1 Hz, um db anheben/absenken; weiche Kanten (fade_ms).
- gainline: Lautstärkelinie, Stützpunkte [[t, db], …], weich interpoliert; ersetzt die vorige Linie derselben Ebene.
            "alle" wirkt im Zeitbereich auf das Ergebnis, eine Ebene auf deren Anteil.
- profil:   klassische Rauschminderung mit Rauschprofil aus p0..p1 (eine Stelle nur mit Geräusch), angewandt auf t0..t1,
            höchstens db (negativ) Dämpfung.
- brumm:    Kerbfilter gegen Netzbrummen (hz = 50 oder 60, harmonics Oberwellen) im Bereich t0..t1.

Lautheit ausgleichen (loudness_suggestion) ist keine Operation: Es schlägt Punkte für die Gainline „alle“ vor, die die App
als gewöhnliche gainline-Operation setzt (also rückgängig zu machen und von Hand nachzuziehen).
"""
from __future__ import annotations
import threading
import numpy as np
from scipy.signal import stft, istft, iirnotch, filtfilt, lfilter
from . import errors
from .extract import _grid
from .i18n import T

GAIN_MIN, GAIN_MAX = -60.0, 12.0
MAX_OPS = 500
MAX_HEAVY = 20                          # höchstens so viele Rauschprofile und Kerbfilter (rechenaufwendig) je Bearbeitung
MAX_POINTS = 2000
XFADE_S = 0.005                         # Überblendung an den Kanten eines neu gerechneten Abschnitts
MUTE_DB = -60.0                         # so tief gilt eine Ebene als stumm (Faktor 0)
KEEP_DB = 1.5                           # Lautheit ausgleichen: so viel Schwankung der Sprache bleibt unberührt (natürlicher Klang)
DB_PER_S = 6.0                          # … und höchstens so schnell ändert sich der Pegel in der Sprache, bei 1 s Reaktion
MIN_SHARE = 0.005                       # Stimm-Ebenen mit weniger Anteil an der Energie werden nicht eigens gezeigt


def _factor(db: float) -> float:
    return 0.0 if db <= MUTE_DB else float(10 ** (db / 20))


def _ramp(x: np.ndarray, a: float, b: float, w: float) -> np.ndarray:
    """1 innerhalb a..b, außerhalb in der Breite w weich (Kosinus) auf 0."""
    if w <= 0:
        return ((x >= a) & (x <= b)).astype(np.float32)
    up = np.clip((x - (a - w)) / w, 0, 1)
    dn = np.clip(((b + w) - x) / w, 0, 1)
    r = np.minimum(up, dn)
    return (0.5 - 0.5 * np.cos(np.pi * r)).astype(np.float32)


def line(points: list, t: np.ndarray) -> np.ndarray:
    """Gainline in dB an den Zeiten t: zwischen den Punkten weich (Kosinus), davor und danach der erste bzw. letzte Wert."""
    if not points:
        return np.zeros(len(t), np.float32)
    p = sorted(points)
    pt, pd = np.array([q[0] for q in p], float), np.array([q[1] for q in p], float)
    i = np.clip(np.searchsorted(pt, t, side="right") - 1, 0, len(pt) - 1)
    j = np.minimum(i + 1, len(pt) - 1)
    span = np.where(pt[j] > pt[i], pt[j] - pt[i], 1.0)
    r = np.clip((t - pt[i]) / span, 0, 1)
    r = 0.5 - 0.5 * np.cos(np.pi * r)
    out = pd[i] + (pd[j] - pd[i]) * r
    out[t <= pt[0]] = pd[0]
    out[t >= pt[-1]] = pd[-1]
    return out.astype(np.float32)


def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    """K-Filter nach ITU-R BS.1770 (Höhenanhebung und Hochpass) für beliebige Abtastraten."""
    G, Q, fc = 3.999843853973347, 0.7071752369554196, 1681.974450955533
    A, w0 = 10 ** (G / 40), 2 * np.pi * fc / sr
    al, cw, sa = np.sin(w0) / (2 * Q), np.cos(w0), np.sqrt(A)
    b = [A * ((A + 1) + (A - 1) * cw + 2 * sa * al), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - 2 * sa * al)]
    a = [(A + 1) - (A - 1) * cw + 2 * sa * al, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - 2 * sa * al]
    x = lfilter(b, a, x)
    Q, fc = 0.5003270373238773, 38.13547087602444
    w0 = 2 * np.pi * fc / sr
    al = np.sin(w0) / (2 * Q)
    return lfilter([1.0, -2.0, 1.0], [1 + al, -2 * np.cos(w0), 1 - al], x)


def _integrated(L: np.ndarray) -> float | None:
    """Integrierte Lautheit nach BS.1770 aus 400-ms-Fenstern mit 75 % Überlappung (Torwerte −70 LUFS und −10 LU)."""
    p = 10 ** ((L + 0.691) / 10)
    on = L > -70
    if not on.any():
        return None
    rel = -0.691 + 10 * np.log10(p[on].mean()) - 10
    on &= L > rel
    return round(float(-0.691 + 10 * np.log10(p[on].mean())), 1) if on.any() else None


def _slew(d: np.ndarray, speech: np.ndarray, step: float) -> np.ndarray:
    """Begrenzt die Änderung je Fenster innerhalb der Sprache auf step dB (vorwärts und rückwärts, damit es nicht nachläuft)."""
    out = d.copy()
    for rng in (range(1, len(d)), range(len(d) - 2, -1, -1)):
        for i in rng:
            j = i - 1 if rng.step == 1 else i + 1
            if speech[i] and speech[j]:
                out[i] = min(max(out[i], out[j] - step), out[j] + step)
    return out


def _pauses(d: np.ndarray, speech: np.ndarray, near: int, far: int) -> np.ndarray:
    """Pegel in Sprechpausen: bis near Fenster vor und nach der Sprache deren Wert (der Wechsel liegt in der Pause, nicht im
    Wort), sonst der kleinere der beiden Nachbarn; ab far Fenstern Abstand wird nichts angehoben (sonst käme das Rauschen hoch)."""
    out = d.copy()
    for a, b in _spans(~speech):
        left = d[a - 1] if a > 0 else None
        right = d[b] if b < len(d) else None
        base = min(v for v in (left, right) if v is not None) if (left is not None or right is not None) else 0.0
        for i in range(a, b):
            dl, dr = i - a + 1, b - i
            if left is not None and dl <= near and (right is None or dl <= dr):
                v = left
            elif right is not None and dr <= near:
                v = right
            else:
                v = base
            out[i] = min(v, 0.0) if min(dl if left is not None else 1e9, dr if right is not None else 1e9) > far else v
    return out


def _simplify(pts: list, tol: float) -> list:
    """Ramer-Douglas-Peucker über (Zeit, dB): so wenige Punkte wie möglich, höchstens tol dB Abweichung."""
    if len(pts) < 3:
        return [list(p) for p in pts]
    P = np.array(pts, float)
    keep = np.zeros(len(P), bool); keep[[0, -1]] = True
    stack = [(0, len(P) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        t, v = P[i + 1:j, 0], P[i + 1:j, 1]
        lin = P[i, 1] + (P[j, 1] - P[i, 1]) * (t - P[i, 0]) / max(P[j, 0] - P[i, 0], 1e-9)
        e = np.abs(v - lin)
        m = int(np.argmax(e))
        if e[m] > tol:
            keep[i + 1 + m] = True
            stack += [(i, i + 1 + m), (i + 1 + m, j)]
    return P[keep].tolist()


def _spans(flags: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate([[0], flags.astype(np.int8), [0]]))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


class Edit:
    def __init__(self, src: np.ndarray, sr: int, masks: dict, names: dict, rest_name: tuple | None = None):
        """src: (Frames, Kanäle) float32. masks: Kennung → komplexe Maske (F, T) im Raster von extract._grid(sr).
        names: Kennung → (deutsch, englisch). rest_name: Name der Rest-Ebene (1 − Summe der Masken) oder None."""
        self.src = np.ascontiguousarray(src if src.ndim == 2 else src[:, None], dtype=np.float32)
        self.sr, self.n = sr, len(self.src)
        self.n_fft, self.hop = _grid(sr)
        self.frames = -(-self.n // self.hop) + 1                        # wie scipy.signal.stft mit Rand und Auffüllen
        self._m = {}                                                   # komplex als zwei float16: ein Viertel des Speichers
        self.names = {}
        for k, m in masks.items():
            self.add(k, m, names[k])
        self.rest_name = rest_name
        self.ops: list[dict] = []
        self.redo: list[dict] = []
        self._cache = None
        self._lock = threading.Lock()                                   # Liste der Bearbeitungen
        self._render_lock = threading.Lock()                            # ein Rendern zur Zeit; Wartende bekommen den Zwischenspeicher

    def add(self, key: str, mask: np.ndarray, name: tuple):
        """Nimmt eine Ebene auf (komplexe Maske F × T). Die Rest-Ebene (1 − Summe) gibt es, sobald rest_name gesetzt ist."""
        m = mask[:, :self.frames]
        if m.shape[1] < self.frames:
            m = np.pad(m, ((0, 0), (0, self.frames - m.shape[1])), mode="edge")
        self._m[key] = np.stack([m.real, m.imag]).astype(np.float16)
        rest = self.names.pop("rest", None)                             # der Rest bleibt am Ende der Liste
        self.names[key] = name
        if rest:
            self.names["rest"] = rest

    def remove(self, key: str):
        self._m.pop(key, None); self.names.pop(key, None)

    @property
    def rest_name(self):
        return self.names.get("rest")

    @rest_name.setter
    def rest_name(self, name):
        self.names.pop("rest", None)
        if name:
            self.names["rest"] = name

    # --- Beschreibung -------------------------------------------------------------------
    def layer_ids(self) -> list[str]:
        return list(self.names)

    def public(self) -> dict:
        from .i18n import language
        en = language() == "en"
        return {"seconds": round(self.n / self.sr, 3), "sample_rate": self.sr, "channels": self.src.shape[1],
                "layers": [{"id": k, "name": v[1] if en else v[0]} for k, v in self.names.items()],
                "ops": list(self.ops), "can_undo": bool(self.ops), "can_redo": bool(self.redo),
                "gain_min_db": GAIN_MIN, "gain_max_db": GAIN_MAX}

    # --- Operationen ----------------------------------------------------------------------
    def _bad(self, de: str, en: str):
        return errors.invalid(T(de, en))

    def _check_range(self, op: dict, a: str = "t0", b: str = "t1") -> tuple[float, float]:
        dur = self.n / self.sr
        t0, t1 = float(op.get(a, 0.0)), float(op.get(b, dur))
        if not (0 <= t0 < t1 <= dur + 1e-6):
            raise self._bad(f"Der Zeitbereich muss innerhalb von 0 bis {dur:.2f} Sekunden liegen und vorwärts laufen.".replace(".", ",", 1),
                            f"The time range must lie within 0 to {dur:.2f} seconds and run forward.")
        return t0, min(t1, dur)

    def _check_layer(self, layer) -> str:
        if layer != "alle" and layer not in self.names:
            raise self._bad("Diese Ebene gibt es nicht.", "This layer does not exist.")
        return layer

    def _check_db(self, db) -> float:
        db = float(db)
        if not GAIN_MIN <= db <= GAIN_MAX:
            raise self._bad(f"Der Pegel liegt zwischen {GAIN_MIN:.0f} und +{GAIN_MAX:.0f} Dezibel.", f"The level is between {GAIN_MIN:.0f} and +{GAIN_MAX:.0f} decibels.")
        return db

    def normalize(self, op: dict) -> dict:
        """Prüft eine Operation und gibt sie in fester Form zurück."""
        kind = op.get("type")
        if kind == "gain":
            t0, t1 = self._check_range(op)
            f0, f1 = float(op.get("f0", 0.0)), float(op.get("f1", self.sr / 2))
            if not 0 <= f0 < f1 <= self.sr / 2 + 1:
                raise self._bad("Der Frequenzbereich muss vorwärts laufen und unter der halben Abtastrate liegen.",
                                "The frequency range must run forward and lie below half the sample rate.")
            fade = float(op.get("fade_ms", 20.0))
            if not 0 <= fade <= 2000:
                raise self._bad("Die Blende liegt zwischen 0 und 2000 Millisekunden.", "The fade is between 0 and 2000 milliseconds.")
            return {"type": "gain", "layer": self._check_layer(op.get("layer", "alle")), "db": self._check_db(op.get("db", 0.0)),
                    "t0": t0, "t1": t1, "f0": f0, "f1": min(f1, self.sr / 2), "fade_ms": fade}
        if kind == "gainline":
            pts = op.get("points") or []
            if len(pts) > MAX_POINTS:
                raise self._bad(f"Höchstens {MAX_POINTS} Punkte je Linie.", f"At most {MAX_POINTS} points per line.")
            dur = self.n / self.sr
            clean = []
            for p in pts:
                t, db = float(p[0]), self._check_db(p[1])
                if not 0 <= t <= dur + 1e-6:
                    raise self._bad("Ein Punkt der Linie liegt außerhalb der Stelle.", "A point of the line lies outside the section.")
                clean.append([min(t, dur), db])
            return {"type": "gainline", "layer": self._check_layer(op.get("layer", "alle")), "points": sorted(clean)}
        if kind == "profil":
            t0, t1 = self._check_range(op)
            p0, p1 = self._check_range(op, "p0", "p1")
            if p1 - p0 < 0.1:
                raise self._bad("Das Rauschprofil braucht mindestens eine Zehntelsekunde.", "The noise profile needs at least a tenth of a second.")
            db = self._check_db(op.get("db", -20.0))
            if db > 0:
                raise self._bad("Die Rauschminderung dämpft nur.", "Noise reduction only attenuates.")
            return {"type": "profil", "t0": t0, "t1": t1, "p0": p0, "p1": p1, "db": db}
        if kind == "brumm":
            t0, t1 = self._check_range(op)
            hz = float(op.get("hz", 50.0))
            if hz not in (50.0, 60.0):
                raise self._bad("Netzbrummen hat 50 oder 60 Hertz.", "Mains hum is 50 or 60 hertz.")
            h = int(op.get("harmonics", 8))
            if not 1 <= h <= 20 or hz * h >= self.sr / 2:
                raise self._bad("Die Zahl der Oberwellen liegt zwischen 1 und 20.", "The number of harmonics is between 1 and 20.")
            return {"type": "brumm", "t0": t0, "t1": t1, "hz": hz, "harmonics": h}
        raise self._bad("Unbekannte Bearbeitung. Möglich sind gain, gainline, profil und brumm.",
                        "Unknown operation. Possible are gain, gainline, profil and brumm.")

    def apply(self, op: dict) -> dict:
        op = self.normalize(op)
        with self._lock:
            if len(self.ops) >= MAX_OPS:
                raise self._bad(f"Höchstens {MAX_OPS} Bearbeitungen. Setze das Ergebnis ein und bearbeite es neu.",
                                f"At most {MAX_OPS} operations. Insert the result and edit it again.")
            if op["type"] in ("profil", "brumm") and sum(o["type"] in ("profil", "brumm") for o in self.ops) >= MAX_HEAVY:
                raise self._bad(f"Höchstens {MAX_HEAVY} Rauschprofile und Brummfilter je Bearbeitung. Nimm einen zurück oder setze das Ergebnis ein.",
                                f"At most {MAX_HEAVY} noise profiles and hum filters per edit. Undo one or insert the result.")
            self.ops.append(op); self.redo.clear(); self._cache = None
        return op

    def undo(self) -> bool:
        with self._lock:
            if not self.ops:
                return False
            self.redo.append(self.ops.pop()); self._cache = None
            return True

    def redo_op(self) -> bool:
        with self._lock:
            if not self.redo:
                return False
            self.ops.append(self.redo.pop()); self._cache = None
            return True

    # --- Rendern -----------------------------------------------------------------------------
    def _lines(self, ops: list) -> dict:
        """Gültige Gainline je Ebene: die zuletzt gesetzte."""
        out = {}
        for op in ops:
            if op["type"] == "gainline":
                out[op["layer"]] = op["points"]
        return {k: v for k, v in out.items() if any(abs(p[1]) > 1e-9 for p in v)}

    def _spectral_frames(self, ops: list) -> np.ndarray:
        """Welche STFT-Bilder neu gerechnet werden müssen (mit Rand)."""
        flags = np.zeros(self.frames, bool)
        tf = np.arange(self.frames) * self.hop / self.sr
        pad = self.n_fft / self.sr
        for op in ops:
            if op["type"] == "gain" and op["db"] != 0:
                w = op["fade_ms"] / 1000
                flags |= (tf >= op["t0"] - w - pad) & (tf <= op["t1"] + w + pad)
            elif op["type"] == "profil":
                flags |= (tf >= op["t0"] - pad) & (tf <= op["t1"] + pad)
        for layer, pts in self._lines(ops).items():
            if layer != "alle":
                on = np.abs(line(pts, tf)) > 1e-6
                on = np.convolve(on, np.ones(2 * (self.n_fft // self.hop) + 1), "same") > 0
                flags |= on
        return flags

    def _gains(self, ops: list, k0: int, k1: int, freqs: np.ndarray) -> dict:
        """Verstärkung je Ebene im Bildbereich k0..k1 (F × T) – nur für Ebenen mit Änderung."""
        tf = np.arange(k0, k1) * self.hop / self.sr
        G = {}
        for op in ops:
            if op["type"] != "gain" or op["db"] == 0:
                continue
            w = op["fade_ms"] / 1000
            wt = _ramp(tf, op["t0"], op["t1"], w)
            if not wt.any():
                continue
            full_band = op["f0"] <= 0 and op["f1"] >= self.sr / 2
            fw = np.ones(len(freqs), np.float32) if full_band else _ramp(freqs, op["f0"], op["f1"], max(30.0, 0.08 * op["f0"]))
            g = 1.0 + (_factor(op["db"]) - 1.0) * fw[:, None] * wt[None, :]
            for layer in ([op["layer"]] if op["layer"] != "alle" else ["alle"]):
                G[layer] = G[layer] * g if layer in G else g
        for layer, pts in self._lines(ops).items():
            if layer == "alle":
                continue
            db = line(pts, tf)
            g = np.where(db <= MUTE_DB, 0.0, 10 ** (db / 20)).astype(np.float32)[None, :]
            G[layer] = G[layer] * g if layer in G else np.broadcast_to(g, (len(freqs), len(tf))).copy()
        return G

    def _profile_gain(self, op: dict, X: np.ndarray, noise_psd: np.ndarray, k0: int, over: float = 1.5) -> np.ndarray:
        """Entscheidungsgerichtete Wiener-Schätzung mit Untergrenze; außerhalb t0..t1 Faktor 1."""
        P = np.abs(X) ** 2
        floor = _factor(op["db"]) if op["db"] > MUTE_DB else 0.0
        G = np.ones_like(P, dtype=np.float32)
        prev = np.zeros(P.shape[0])
        Nn = over * noise_psd + 1e-12
        for j in range(P.shape[1]):
            post = P[:, j] / Nn
            prio = 0.98 * prev / Nn + 0.02 * np.maximum(post - 1, 0)
            g = prio / (1 + prio)
            G[:, j] = np.maximum(g, floor)
            prev = (g * np.abs(X[:, j])) ** 2
        tf = np.arange(k0, k0 + P.shape[1]) * self.hop / self.sr
        wt = _ramp(tf, op["t0"], op["t1"], 0.02)
        return 1.0 + (G - 1.0) * wt[None, :]

    def _noise_psd(self, op: dict) -> np.ndarray:
        a, b = int(op["p0"] * self.sr), int(op["p1"] * self.sr)
        mono = self.src[a:b].mean(1)
        Xn = stft(mono, self.sr, nperseg=self.n_fft, noverlap=self.n_fft - self.hop)[2]
        return np.mean(np.abs(Xn) ** 2, 1)

    def _mask(self, k: str, k0: int, k1: int) -> np.ndarray:
        m = self._m[k][:, :, k0:k1].astype(np.float32)
        return m[0] + 1j * m[1]

    def _segment(self, ops: list, k0: int, k1: int, solo: str | None = None) -> tuple[int, int, np.ndarray]:
        """Rechnet die Bilder k0..k1 neu. Gibt (a, b, Ton) zurück; a..b ist der Bereich, in dem der Ton gilt."""
        n_fft, hop = self.n_fft, self.hop
        s0 = max(0, (k0 - 2 * (n_fft // hop)) * hop)
        s1 = min(self.n, (k1 + 2 * (n_fft // hop)) * hop)
        j0 = s0 // hop
        seg = self.src[s0:s1]
        freqs = np.fft.rfftfreq(n_fft, 1.0 / self.sr)
        out = np.empty_like(seg)
        Xs = [stft(seg[:, c], self.sr, nperseg=n_fft, noverlap=n_fft - hop)[2] for c in range(seg.shape[1])]
        T_ = Xs[0].shape[1]
        kk1 = min(self.frames, j0 + T_)
        G = self._gains(ops, j0, kk1, freqs)
        H = np.ones((len(freqs), kk1 - j0), np.complex64)
        masks = {k: self._mask(k, j0, kk1) for k in self._m}
        rest = (1.0 - sum(masks.values())) if "rest" in self.names else None
        layers = dict(masks); layers.update({"rest": rest} if rest is not None else {})
        if solo is not None:                                            # eine Ebene allein, so wie sie im Original steckt
            H = layers[solo]
        else:
            for k, g in G.items():
                if k == "alle":
                    continue
                H = H + (g - 1.0) * layers[k]
            if "alle" in G:
                H = H * G["alle"]
        H = H.astype(np.complex64)
        mono_X = None
        for op in (ops if solo is None else []):
            if op["type"] == "profil":
                if mono_X is None:
                    mono_X = stft(seg.mean(1), self.sr, nperseg=n_fft, noverlap=n_fft - hop)[2][:, :kk1 - j0]
                H = H * self._profile_gain(op, mono_X, self._noise_psd(op), j0)
        for c in range(seg.shape[1]):
            X = Xs[c][:, :kk1 - j0]
            y = istft(X * H, self.sr, nperseg=n_fft, noverlap=n_fft - hop)[1]
            y = np.asarray(y[:len(seg)], np.float32)
            out[:len(y), c] = y
            if len(y) < len(seg):
                out[len(y):, c] = 0
        a = max(s0, k0 * hop - n_fft) if s0 > 0 else 0
        b = min(s1, k1 * hop + n_fft) if s1 < self.n else self.n
        return a, b, out[a - s0:b - s0]

    def _paste(self, y: np.ndarray, a: int, b: int, part: np.ndarray):
        """Setzt einen neu gerechneten Abschnitt mit kurzer Überblendung ein."""
        x = int(XFADE_S * self.sr)
        part = part.copy()
        if a > 0 and b - a > 2 * x:
            w = np.linspace(0, 1, x, dtype=np.float32)[:, None]
            part[:x] = y[a:a + x] * (1 - w) + part[:x] * w
        if b < self.n and b - a > 2 * x:
            w = np.linspace(1, 0, x, dtype=np.float32)[:, None]
            part[-x:] = y[b - x:b] * (1 - w) + part[-x:] * w
        y[a:b] = part

    def _hum(self, y: np.ndarray, op: dict):
        a, b = int(op["t0"] * self.sr), int(op["t1"] * self.sr)
        pad = int(0.5 * self.sr)                                        # Einschwingen des Filters außerhalb des Bereichs
        s0, s1 = max(0, a - pad), min(self.n, b + pad)
        seg = y[s0:s1].astype(np.float64)
        for h in range(1, op["harmonics"] + 1):
            f = op["hz"] * h
            bb, aa = iirnotch(f, Q=max(10.0, f / 4.0), fs=self.sr)       # Kerbe rund 4 Hz breit
            seg = filtfilt(bb, aa, seg, axis=0)                           # ohne Phasenverschiebung: sauber überblendbar
        seg = seg.astype(np.float32)
        w = _ramp(np.arange(s0, s1) / self.sr, op["t0"], op["t1"], 0.02)[:, None]
        y[s0:s1] = y[s0:s1] * (1 - w) + seg * w

    def render(self, solo: str | None = None, cancelled=None, span: tuple | None = None, ops: list | None = None) -> np.ndarray:
        """Das Ergebnis (Frames, Kanäle). Mit solo: nur diese Ebene, unbearbeitet (zum Abhören), nur im Bereich span (Samples).
        cancelled: Rückruf, der zwischen den Stücken gefragt wird; dann Abbruch. Gerendert wird nacheinander, nie gleichzeitig."""
        if solo is not None and solo not in self.names:
            raise self._bad("Diese Ebene gibt es nicht.", "This layer does not exist.")
        with self._render_lock:
            return self._render(solo, cancelled or (lambda: False), span, ops)

    def _render(self, solo, cancelled, span, given=None) -> np.ndarray:
        with self._lock:
            ops = list(self.ops) if given is None else list(given)
            if solo is None and given is None and self._cache is not None:
                return self._cache
        if solo is not None:
            y = np.zeros_like(self.src)
            flags = np.ones(self.frames, bool)
            if span is not None:
                k = np.arange(self.frames) * self.hop
                flags = (k >= span[0] - self.n_fft) & (k <= span[1] + self.n_fft)
        else:
            y = self.src.copy()
            flags = self._spectral_frames(ops)
        for k0, k1 in _spans(flags):
            step = max(1, int(30 * self.sr / self.hop))                 # lange Abschnitte in Stücken (Speicher)
            for c0 in range(k0, k1, step):
                if cancelled():
                    raise errors.cancelled()
                a, b, part = self._segment(ops, c0, min(k1, c0 + step), solo)
                if solo is None:
                    self._paste(y, a, b, part)
                else:
                    y[a:b] = part
        if solo is not None:
            return y
        for op in ops:
            if op["type"] == "brumm":
                if cancelled():
                    raise errors.cancelled()
                self._hum(y, op)
        pts = self._lines(ops).get("alle")
        if pts:
            g = line(pts, np.arange(self.n) / self.sr)
            on = np.abs(g) > 1e-9
            f = np.where(g <= MUTE_DB, 0.0, 10 ** (g / 20)).astype(np.float32)
            y[on] *= f[on, None]
        if solo is None and given is None:
            with self._lock:
                if self.ops == ops:
                    self._cache = y
        return y

    # --- Lautheit ausgleichen ------------------------------------------------------------------
    def loudness_suggestion(self, t0: float | None = None, t1: float | None = None, max_db: float = 12.0, window_s: float = 0.7,
                            target_lufs: float | None = -23.0, cancelled=None) -> dict:
        """Schlägt eine Gainline „alle“ vor, die die Sprache gleichmäßig laut macht (Lautheit nach ITU-R BS.1770, gemessen wie
        „Momentary“ in 400-ms-Fenstern, nur Sprachfenster). Gemessen wird das Ergebnis ohne die bisherige Linie „alle“.
        Ziel: target_lufs (Vorgabe −23 wie EBU R128) für den Median der Sprachfenster; None = die Stelle behält ihren Median.
        Damit es natürlich klingt: Der Abstand zum Ziel ist ein fester Grundpegel; Schwankungen um den Median bis KEEP_DB
        bleiben unberührt, größere werden bis auf KEEP_DB ausgeglichen; in der Sprache ändert sich der Pegel höchstens langsam,
        Wechsel liegen in den Pausen. Pausen werden nicht angehoben, Spitzen bleiben unter −1 dBFS.
        Mit t0..t1 nur dort; die bisherige Linie außerhalb bleibt, an den Rändern wird weich übergeblendet.
        window_s: wie schnell die Korrektur arbeitet – über so viele Sekunden Sprache wird der Pegel gemittelt (0,2 = fast jedes
        Wort, 5 = nur ganze Absätze)."""
        dur = self.n / self.sr
        t0, t1 = self._check_range({"t0": 0.0 if t0 is None else t0, "t1": dur if t1 is None else t1})
        max_db = float(max_db)
        if not 1.0 <= max_db <= GAIN_MAX:
            raise self._bad(f"Der Ausgleich liegt zwischen 1 und {GAIN_MAX:.0f} Dezibel.", f"The correction is between 1 and {GAIN_MAX:.0f} decibels.")
        if target_lufs is not None and not -40.0 <= float(target_lufs) <= -10.0:
            raise self._bad("Die Ziellautheit liegt zwischen −40 und −10 LUFS.", "The target loudness is between −40 and −10 LUFS.")
        window_s = float(window_s)
        if not 0.2 <= window_s <= 5.0:
            raise self._bad("Die Reaktionszeit liegt zwischen 0,2 und 5 Sekunden.", "The response time is between 0.2 and 5 seconds.")
        if t1 - t0 < 2.0:
            raise self._bad("Zum Ausgleichen braucht es mindestens zwei Sekunden.", "Levelling needs at least two seconds.")
        with self._lock:
            ops = list(self.ops)
        old = self._lines(ops).get("alle", [])
        y = self.render(cancelled=cancelled, ops=[o for o in ops if not (o["type"] == "gainline" and o["layer"] == "alle")])
        hop, win = int(0.1 * self.sr), int(0.4 * self.sr)
        a, b = int(t0 * self.sr), int(t1 * self.sr)
        z = np.zeros(len(y))
        for c in range(y.shape[1]):
            z += np.square(_k_weight(y[:, c].astype(np.float64), self.sr))
        cs = np.concatenate([[0.0], np.cumsum(z)])
        pk = np.abs(y).max(1)
        starts = np.arange(a, max(a + 1, b - win + 1), hop)
        ends = np.minimum(starts + win, b)
        ms = (cs[ends] - cs[starts]) / np.maximum(ends - starts, 1)
        L = -0.691 + 10 * np.log10(ms + 1e-12)
        peak = np.array([pk[s:e].max() if e > s else 0.0 for s, e in zip(starts, ends)])
        frac = self._speech_share(starts, ends)
        loud = np.percentile(L, 95)
        speech = (L > max(loud - 30.0, -70.0)) & (frac >= 0.5)
        if speech.sum() < 5:
            raise self._bad("Hier ist zu wenig Sprache zum Ausgleichen.", "There is too little speech here to level.")
        median = float(np.median(L[speech]))
        target = median if target_lufs is None else float(target_lufs)
        k = int(round(window_s / 0.1)) | 1                               # über window_s glätten (ungerade Fensterzahl), nur über Sprache
        core = speech & np.r_[False, speech[:-1]] & np.r_[speech[1:], False]   # Randfenster liegen halb in der Pause
        core |= speech & (np.convolve(core, np.ones(9), "same") == 0)          # sehr kurze Stücke trotzdem messen
        num = np.convolve(np.where(core, L, 0.0), np.ones(k), "same")
        den = np.convolve(core.astype(float), np.ones(k), "same")
        Ls = np.where(speech, num / np.maximum(den, 1e-9), median)
        dyn = median - Ls
        dyn = np.sign(dyn) * np.maximum(np.abs(dyn) - KEEP_DB, 0.0)      # natürliche Schwankung bleibt, nur größere wird ausgeglichen
        d = np.clip((target - median) + np.clip(dyn, -max_db, max_db), GAIN_MIN, GAIN_MAX)   # max_db: nur die Schwankungen
        d = _slew(d, speech, DB_PER_S * 0.1 / window_s)                # in der Sprache nur langsam ändern (kein Pumpen)
        d = np.minimum(d, -1.0 - 20 * np.log10(np.maximum(peak, 1e-6)))  # keine Spitze über −1 dBFS
        d = _pauses(d, speech, near=2, far=4)
        tc = (starts + (ends - starts) / 2) / self.sr
        ts = np.arange(a, b) / self.sr
        for _ in range(4):                                               # Linie ist weich und vereinfacht: Spitzen nachprüfen
            pts = _simplify(list(zip(tc.tolist(), d.tolist())), 0.75)
            over = 20 * np.log10(np.maximum(pk[a:b], 1e-9)) + line(pts, ts) + 1.0
            ex = np.array([over[s - a:e - a].max() if e > s else -np.inf for s, e in zip(starts, ends)])
            if ex.max() <= 0:
                break
            hit = ex > 0
            hit = np.convolve(hit, np.ones(5), "same") > 0               # Nachbarn mit, sonst zieht die Kurve die Spitze wieder hoch
            d = np.where(hit, d - np.maximum(ex, 0) - 0.5, d)
        edge = 0.2
        keep = [p for p in old if p[0] < t0 - 1e-6 or p[0] > t1 + 1e-6]
        new = [[t, v] for t, v in pts if t0 + edge <= t <= t1 - edge]
        if t0 > 1e-6:
            new.insert(0, [t0, float(line(old, np.array([t0]))[0])])
        if t1 < dur - 1e-6:
            new.append([t1, float(line(old, np.array([t1]))[0])])
        out = sorted([[round(t, 3), round(float(np.clip(v, GAIN_MIN, GAIN_MAX)), 1) + 0.0] for t, v in keep + new])
        g2 = 10 ** (line(out, ts) / 10)                                  # Lautheit danach (Linie ändert sich langsam: K-Filter vertauschbar)
        cs2 = np.concatenate([[0.0], np.cumsum(z[a:b] * g2)])
        ms2 = (cs2[ends - a] - cs2[starts - a]) / np.maximum(ends - starts, 1)
        L2 = -0.691 + 10 * np.log10(ms2 + 1e-12)
        return {"points": out[:MAX_POINTS], "target_lufs": None if target_lufs is None else round(target, 1),
                "before_lufs": round(median, 1), "after_lufs": round(float(np.median(L2[speech])), 1),
                "integrated_before_lufs": _integrated(L), "integrated_after_lufs": _integrated(L2),
                "speech_s": round(float(speech.sum()) * 0.1, 1), "t0": t0, "t1": t1, "max_db": max_db, "window_s": window_s}

    def _speech_share(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """Anteil der Sprache (alles außer der Ebene „Geräusch“) an der Energie des Originals je Fenster. Ohne Geräusch-Ebene 1."""
        if "geraeusch" not in self._m:
            return np.ones(len(starts))
        sp, al = np.zeros(self.frames), np.zeros(self.frames)
        step = max(1, int(30 * self.sr / self.hop))
        for k0 in range(0, self.frames, step):
            k1 = min(self.frames, k0 + step)
            s0 = max(0, (k0 - 2 * (self.n_fft // self.hop)) * self.hop)
            s1 = min(self.n, (k1 + 2 * (self.n_fft // self.hop)) * self.hop)
            X = stft(self.src[s0:s1].mean(1), self.sr, nperseg=self.n_fft, noverlap=self.n_fft - self.hop)[2]
            j0 = s0 // self.hop
            X = X[:, k0 - j0:k1 - j0]
            P = np.abs(X) ** 2
            g = self._mask("geraeusch", k0, k0 + X.shape[1])
            sp[k0:k0 + X.shape[1]] = np.sum(np.abs(1.0 - g) ** 2 * P, 0)
            al[k0:k0 + X.shape[1]] = np.sum(P, 0)
        cs_sp, cs_al = np.concatenate([[0.0], np.cumsum(sp)]), np.concatenate([[0.0], np.cumsum(al)])
        f0 = np.clip(starts // self.hop, 0, self.frames); f1 = np.clip(-(-ends // self.hop), 0, self.frames)
        f1 = np.maximum(f1, f0 + 1).clip(max=self.frames)
        return (cs_sp[f1] - cs_sp[f0]) / (cs_al[f1] - cs_al[f0] + 1e-20)

    def part(self, what: str, t0: float, t1: float) -> np.ndarray:
        """Zum Abhören im Bereich t0..t1: original, ergebnis, differenz (was die Bearbeitung entfernt hat) oder ebene:<id>
        (der unbearbeitete Inhalt einer Ebene)."""
        dur = self.n / self.sr
        a, b = int(min(max(0.0, t0), dur) * self.sr), int(min(max(0.0, t1), dur) * self.sr)
        if b <= a:
            raise self._bad("Der Bereich zum Abhören ist leer.", "The range to listen to is empty.")
        if what == "original":
            return self.src[a:b]
        if what == "ergebnis":
            return self.render()[a:b]
        if what == "differenz":
            return self.src[a:b] - self.render()[a:b]
        if what.startswith("ebene:"):
            return self.render(solo=what[6:], span=(a, b))[a:b]
        raise self._bad("Abhören geht von original, ergebnis, differenz oder ebene:<Kennung>.",
                        "Listening works for original, ergebnis, differenz or ebene:<id>.")


def speech_ratio(X: np.ndarray, clean: np.ndarray) -> np.ndarray:
    """Anteil der Sprache je Zeit-Frequenz-Punkt: entrauschte Fassung zu Original als komplexes Verhältnis, Betrag höchstens 1.
    Geräusch = 1 − Sprache; Stimme v = Sprache × Maske v (extract.mask); der Rest ist Sprache, die keiner Person sicher gehört."""
    S = (clean * np.conj(X) / (np.abs(X) ** 2 + 1e-10)).astype(np.complex64)
    a = np.abs(S)
    big = a > 1.0
    S[big] /= a[big]
    return S


def share(mask: np.ndarray, X: np.ndarray) -> float:
    """Anteil einer Ebene an der Energie des Originals (0..1)."""
    P = np.abs(X) ** 2
    return float(np.sum(np.abs(mask) ** 2 * P) / (np.sum(P) + 1e-20))


def build_masks(X: np.ndarray, clean: np.ndarray, voices: list[np.ndarray]) -> dict:
    """Für Tests und Spikes: alle Ebenen auf einmal (im Dienst baut jobs._edit sie einzeln, des Speichers wegen)."""
    S = speech_ratio(X, clean)
    masks = {"geraeusch": 1.0 - S}
    if not voices:
        masks["stimme1"] = S
    for i, v in enumerate(voices):
        masks[f"stimme{i + 1}"] = S * v[:, :S.shape[1]]
    return masks
