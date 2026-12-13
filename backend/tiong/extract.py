"""Stimme freistellen: aus den Teilstimmen des Trennmodells eine Person zusammensetzen und neu mischen. Reine Rechnung, keine Modelle.

Das Trennmodell (engines/separation.py) liefert je Fenster zwei Teilstimmen und zu jeder einen Stimmabdruck. Hier wird
daraus (1) die Liste der Sprecher (gruppiert nach Stimmabdruck), (2) die Zielstimme über die ganze Stelle und (3) die
neue Mischung in voller Bandbreite und Kanalzahl des Originals.

Die neue Mischung entsteht nicht aus dem Modellton (16 kHz), sondern als Maske auf dem Original: Jeder Zeit-Frequenz-Punkt
des Originals wird anteilig der Zielstimme oder dem Rest zugeschlagen. Zielstimme + Rest ergeben deshalb immer exakt das
Original, Länge und Lage ändern sich nicht um ein Sample, und Höhen über 8 kHz bleiben erhalten.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.signal import istft, stft
from . import audio

SR = 16000                       # Rate der Modelle
STEP, FIELD = 270, 991           # Raster der Sprecher-Segmentierung (engines/separation.py)
# Gemessen an 8 Mitschnitten aus VoxConverse: Stücke derselben Person 0,76 im Mittel (5 % unter 0,60),
# verschiedener Personen 0,48 (5 % über 0,65).
CLUSTER = 0.62                   # Gruppieren: mittlere Ähnlichkeit der Stimmabdrücke darüber = dieselbe Person
SAME_PERSON = 0.72               # eine Gruppe, deren Mittel der Referenz so ähnlich ist, ist die Zielperson selbst
FLOOR = 0.40                     # darunter ist ein Stück sicher nicht die Zielperson
MERGE = 0.70                     # Gruppen, deren Mittel so ähnlich sind, sind dieselbe Person (einzelne Abdrücke streuen stärker)
MERGE_STREAMS = 0.50             # dasselbe für Gruppen nur aus Teilstimmen: deren Abdrücke streuen noch stärker
MIN_SPEAKER_S = 2.0              # wer kürzer allein spricht, wird nicht als eigene Person angeboten
MAX_SPEAKERS = 6
PREVIEW_S = 5.0
OUTPUTS = ("vordergrund", "isolieren")
GAIN_MIN, GAIN_MAX, GAIN_DEFAULT = 3.0, 30.0, 12.0
EDGE_S = 0.03
VEIL_BLOCK_S = 0.4               # verdeckte Überlappung: geprüft wird in Blöcken dieser Länge
VEIL_LEVEL = 0.02                # eine Teilstimme „trägt“ in einem Block, wenn er mindestens 2 % der Energie des lautesten Blocks im Fenster hat (−17 dB)                    # Überblendzeit an den Sprecherwechseln


@dataclass
class Analysis:
    """Was das Rechenwerk über die Stelle gemessen hat (engines/separation.py: analyze). Nur im Arbeitsspeicher."""
    act: np.ndarray              # (Fenster, Bilder, 3): 1, wo der Sprecher des Fensters spricht
    win_frames: np.ndarray       # erstes Bild je Fenster
    pieces: np.ndarray           # (n, 4): Stücke, in denen jemand allein spricht – Fenster, Sprecher, erstes Bild, Bild nach dem letzten
    piece_emb: np.ndarray        # (n, D): Stimmabdruck je Stück
    chunk_starts: np.ndarray     # Anfang (Samples, 16 kHz) jeder getrennten Überlappung
    chunks: np.ndarray           # (m, 2, W): die beiden Teilstimmen je Überlappung
    chunk_emb: np.ndarray        # (m, 2, D): ihr Stimmabdruck
    frames: int                  # Länge der Stelle bei 16 kHz


@dataclass
class Speaker:
    index: int
    centroid: np.ndarray
    seconds: float               # wie lange die Person ungefähr spricht
    preview: np.ndarray          # Hörprobe (16 kHz)

    def public(self, job_id: str) -> dict:
        return {"index": self.index, "seconds": round(self.seconds, 1), "preview": f"/v1/jobs/{job_id}/speakers/{self.index}/preview"}


def _unit(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v) + 1e-9)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _hidden(an: Analysis) -> list[tuple[int, int, int, int]]:
    """Sprecher, die in ihrem Fenster nie allein sprechen (kein Stück, kein eigener Stimmabdruck): Für jeden die Teilstimme
    aus dem Trennmodell, die dort laut ist, wo er spricht. Ergebnis: (Fenster, Sprecher, Überlappung, Teilstimme)."""
    out = []
    W = an.chunks.shape[2] if len(an.chunks) else 0
    known = {(int(w), int(l)) for w, l, _, _ in an.pieces}
    for w, l in zip(*np.nonzero(an.act.sum(1) * STEP >= SR // 2)):
        if (int(w), int(l)) in known:
            continue
        g = int(an.win_frames[w]); A = an.act[w]
        best = (0.0, None)
        for c, a in enumerate(an.chunk_starts):
            f0 = int(a) // STEP - g
            lo, hi = max(f0, 0), min(f0 + W // STEP, len(A))
            if hi - lo < 10:
                continue
            on = A[lo:hi, l] == 1
            off = (A[lo:hi].sum(1) >= 1) & ~on                           # andere sprechen, dieser Sprecher nicht
            if on.sum() * STEP < SR // 2:
                continue
            e = an.chunks[c].astype(np.float32)[:, (lo - f0) * STEP:(hi - f0) * STEP] ** 2
            e = e[:, :(hi - lo) * STEP].reshape(2, hi - lo, STEP).sum(2)
            share = e[:, on].sum(1) / (e[:, on].sum() + 1e-9) - (e[:, off].sum(1) / (e[:, off].sum() + 1e-9) if off.sum() > 5 else 0.5)
            k = int(np.argmax(share))
            if np.any(an.chunk_emb[c, k]) and on.sum() * (share[k] - share[1 - k]) > best[0]:
                best = (float(on.sum() * (share[k] - share[1 - k])), (c, k))
        if best[1] is not None:
            out.append((int(w), int(l), *best[1]))
    return out


def veiled(an: Analysis) -> tuple[np.ndarray, list[tuple[int, int, np.ndarray]]]:
    """Fenster, in denen das Trennmodell zwei Stimmen findet: Dort gilt durchgehend sein Ergebnis, nicht die Segmentierung.

    Die Segmentierung meldet immer wieder „spricht allein“, wo in Wahrheit zwei sprechen (jemand redet durchgehend über eine
    andere Person, oder jemand fällt ins Wort) – dann käme sekundenweise die volle Mischung durch. Das Trennmodell hält die
    beiden Stimmen über ein Fenster hinweg auseinander, auch wenn sie sich abwechseln.
    Ein Fenster zählt, wenn jede der beiden Teilstimmen mindestens eine Sekunde lang deutlich trägt.
    Ergebnis: je Bild wahr/falsch; dazu die Teilstimmen dieser Fenster als (Fenster, Teilstimme, Bilder, in denen sie trägt) –
    sie sind sauberere Stimmproben als kurze Solo-Stücke.
    """
    total = int(an.win_frames[-1]) + an.act.shape[1]
    veil = np.zeros(total, bool); streams = []
    W = an.chunks.shape[2] if len(an.chunks) else 0
    B = int(VEIL_BLOCK_S * SR)
    for c, a in enumerate(an.chunk_starts):
        e = (an.chunks[c].astype(np.float32)[:, :W // B * B] ** 2).reshape(2, -1, B).sum(2)        # Energie je Block und Teilstimme
        active = e > VEIL_LEVEL * (e.max() + 1e-12)
        if min(active[0].sum(), active[1].sum()) * VEIL_BLOCK_S < 1.0:
            continue
        veil[int(a) // STEP + 3:(int(a) + W) // STEP - 3] = True         # knapp innerhalb des Fensters: Am Rand gibt es kein Trennergebnis
        for k in range(2):
            if np.any(an.chunk_emb[c, k]):
                f = np.zeros(total, bool)
                for b in np.nonzero(active[k])[0]:
                    f[(int(a) + b * B) // STEP:(int(a) + (b + 1) * B) // STEP + 1] = True
                streams.append((c, k, f))
    return veil, streams


def _clusters(an: Analysis) -> list[dict]:
    """Gruppiert alle Stimmabdrücke: Stücke (allein gesprochen), die Teilstimmen der Sprecher, die nie allein sprechen, und
    die Teilstimmen verdeckter Überlappungen. Stücke, die in einer verdeckten Überlappung liegen, sind Mischungen und zählen nicht."""
    hid = _hidden(an)
    veil, streams = veiled(an)
    clean = [i for i, (w, _, f0, f1) in enumerate(an.pieces) if veil[int(an.win_frames[w]) + f0:int(an.win_frames[w]) + f1].mean() < 0.5]
    E = [an.piece_emb[i] for i in clean] + [an.chunk_emb[c, k] for _, _, c, k in hid] + [an.chunk_emb[c, k] for c, k, _ in streams]
    wt = [float(an.pieces[i][3] - an.pieces[i][2]) * STEP / SR / 2 for i in clean] \
        + [float((an.act[w][:, l] == 1).sum()) * STEP / SR / 2 for w, l, _, _ in hid] + [float(f.sum()) * STEP / SR / 2 for _, _, f in streams]
    if not E:
        return []
    E, wt = np.array(E), np.array(wt)
    labels = np.array([1]) if len(E) == 1 else fcluster(linkage(E, method="average", metric="cosine"), t=1.0 - CLUSTER, criterion="distance")
    P, H = len(clean), len(clean) + len(hid)
    out = []
    for lab in np.unique(labels):
        m = np.nonzero(labels == lab)[0]
        heard = np.zeros(int(an.win_frames[-1]) + an.act.shape[1], bool)   # Fenster überdecken sich: jede Stelle nur einmal zählen
        for i in m:
            if i < P:
                w, _, f0, f1 = an.pieces[clean[i]]; heard[int(an.win_frames[w]) + f0:int(an.win_frames[w]) + f1] = True
            elif i < H:
                w, l = hid[i - P][:2]; heard[int(an.win_frames[w]) + np.nonzero(an.act[w][:, l] == 1)[0]] = True
            else:
                heard |= streams[i - H][2]
        out.append({"heard": heard, "sum": (E[m] * wt[m, None]).sum(0),
                    "pieces": [clean[i] for i in m if i < P],
                    "hidden": [hid[i - P] for i in m if P <= i < H] + [(None, None, streams[i - H][0], streams[i - H][1]) for i in m if i >= H]})
    out = _merge(out)
    for c in out:
        c["seconds"], c["centroid"] = float(c.pop("heard").sum()) * STEP / SR, _unit(c.pop("sum"))
    out.sort(key=lambda c: -c["seconds"])
    return out


def _merge(groups: list[dict]) -> list[dict]:
    """Führt Gruppen derselben Person zusammen. Einzelne Stimmabdrücke streuen, besonders die der Teilstimmen; dann zerfällt
    eine Person beim Gruppieren in mehrere Gruppen, deren Mittel sich aber sehr ähnlich sind (gemessen an einem echten
    Interview: 0,73 und 0,81, verschiedene Personen bis 0,71). Nie zusammen kommen zwei Gruppen, die das Trennmodell im selben
    Fenster als zwei verschiedene Stimmen gehört hat. Hat eine der beiden Gruppen kein einziges Stück, in dem die Person allein
    spricht, reicht eine geringere Ähnlichkeit: Abdrücke von Teilstimmen derselben Person liegen gemessen oft nur bei 0,4–0,6."""
    while len(groups) > 1:
        best, pair = 0.0, None
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                ca = {h[2] for h in a["hidden"]}; cb = {h[2] for h in b["hidden"]}
                if ca & cb:                                         # dasselbe Fenster, verschiedene Teilstimmen
                    continue
                sim = float(_unit(a["sum"]) @ _unit(b["sum"]))
                need = MERGE if a["pieces"] and b["pieces"] else MERGE_STREAMS
                if sim >= need and sim - need >= best - 1e-9 and (pair is None or sim - need > best):
                    best, pair = sim - need, (i, j)
        if pair is None:
            return groups
        a, b = groups[pair[0]], groups.pop(pair[1])
        a["heard"] = a["heard"] | b["heard"]; a["sum"] = a["sum"] + b["sum"]
        a["pieces"] += b["pieces"]; a["hidden"] += b["hidden"]
    return groups


def speakers(an: Analysis, mix16: np.ndarray) -> list[Speaker]:
    """Die Personen der Stelle, gruppiert nach Stimmabdruck. Reihenfolge: wer am längsten spricht, zuerst."""
    found = [c for c in _clusters(an) if c["seconds"] >= MIN_SPEAKER_S][:MAX_SPEAKERS]
    return [Speaker(n, c["centroid"], c["seconds"], _preview(an, mix16, c)) for n, c in enumerate(found)]


def _preview(an: Analysis, mix16: np.ndarray, cluster: dict) -> np.ndarray:
    """Hörprobe: die längste Stelle, an der die Person allein spricht. Spricht sie nie allein: ihre Teilstimme aus dem Trennmodell."""
    x = np.zeros(0, np.float32)
    if cluster["pieces"]:
        # aufeinanderfolgende Stücke desselben Beitrags hängen zusammen: vom längsten Stück aus bis zu PREVIEW_S nehmen
        w, l, f0, f1 = an.pieces[max(cluster["pieces"], key=lambda i: an.pieces[i][3] - an.pieces[i][2])]
        A = an.act[w]; solo = (A[:, l] == 1) & (A.sum(1) == 1)
        while f1 < len(A) and solo[f1] and (f1 - f0) * STEP < PREVIEW_S * SR: f1 += 1
        while f0 > 0 and solo[f0 - 1] and (f1 - f0) * STEP < PREVIEW_S * SR: f0 -= 1
        a = (int(an.win_frames[w]) + f0) * STEP
        x = np.asarray(mix16[a:min(a + (f1 - f0) * STEP + FIELD - STEP, len(mix16))], np.float32)
    if len(x) < SR and cluster["hidden"]:
        _, _, c, k = cluster["hidden"][0]
        x = an.chunks[c, k].astype(np.float32)
        m = int(PREVIEW_S * SR)
        if len(x) > m:                                              # die fünf Sekunden, in denen die Teilstimme am lautesten ist
            e = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)]); i = int(np.argmax(e[m:] - e[:-m])); x = x[i:i + m]
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    return audio.fade_edges(x * min(0.5 / (peak or 1.0), 20.0), SR, 20.0)


def _rivals(an: Analysis, ref: np.ndarray) -> list[np.ndarray]:
    """Die anderen Personen der Stelle: alle Gruppen außer der, die der Referenz am ähnlichsten ist (das ist die Zielperson,
    auch wenn Hall oder ein anderes Mikrofon die Ähnlichkeit drückt), und außer denen, die ihr so ähnlich sind, dass es
    dieselbe Person sein muss."""
    cl = [c for c in _clusters(an) if c["seconds"] >= MIN_SPEAKER_S]
    sims = [float(c["centroid"] @ ref) for c in cl]
    best = int(np.argmax(sims)) if sims and max(sims) >= FLOOR else -1
    return [c["centroid"] for i, c in enumerate(cl) if i != best and sims[i] < SAME_PERSON]


def activity(an: Analysis, ref: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Wer spricht wann: je Bild (alle 270 Samples) 1/0 für die Zielperson und für alle anderen. Dritter Wert: Sekunden,
    in denen die Zielperson spricht.

    Jedes Stück (allein gesprochen, mit Stimmabdruck) gehört der Zielperson, wenn es ihr ähnlicher ist als jeder anderen
    Person der Stelle. Was dazwischen liegt (Überlappungen, kurze Einwürfe), folgt dem zeitlich nächsten Stück desselben
    Sprechers. Sprecher ganz ohne Stück bekommen den Abdruck ihrer Teilstimme aus dem Trennmodell.
    """
    ref = _unit(np.asarray(ref, np.float32))
    nW, F, _ = an.act.shape
    total = int(an.win_frames[-1]) + F
    rivals = _rivals(an, ref)

    def is_target(e: np.ndarray) -> bool:
        s = float(e @ ref)
        return s >= FLOOR and all(s >= float(e @ r) for r in rivals)

    lab = np.zeros((nW, F, 3), np.int8)                             # 1 Zielperson, -1 andere, 0 offen
    by_track: dict = {}
    for i, (w, l, f0, f1) in enumerate(an.pieces):
        by_track.setdefault((int(w), int(l)), []).append((int(f0), int(f1), is_target(an.piece_emb[i])))
    for (w, l), ps in by_track.items():
        on = np.nonzero(an.act[w][:, l] == 1)[0]
        mid = np.array([(f0 + f1) / 2 for f0, f1, _ in ps]); val = np.array([1 if t else -1 for _, _, t in ps], np.int8)
        lab[w, on, l] = val[np.argmin(np.abs(on[:, None] - mid[None, :]), axis=1)]       # nächstes Stück desselben Sprechers
        for f0, f1, t in ps:
            lab[w, f0:f1, l] = 1 if t else -1
    for w, l, c, k in _hidden(an):
        lab[w, an.act[w][:, l] == 1, l] = 1 if is_target(an.chunk_emb[c, k]) else -1
    for w in range(nW):                                             # wer gleichzeitig mit der Zielperson spricht, ist jemand anderes
        A = an.act[w]
        for l in range(3):
            open_ = (A[:, l] == 1) & (lab[w, :, l] == 0)
            if open_.any():
                lab[w, open_, l] = -1                               # Rest ohne jeden Abdruck (unter einer halben Sekunde): nicht die Zielperson
    wgt = np.hanning(F).astype(np.float32) + 0.05                  # Fenstermitte zählt mehr als der Rand
    pt = np.zeros(total, np.float32); po = np.zeros(total, np.float32); cov = np.zeros(total, np.float32)
    for w in range(nW):
        g = int(an.win_frames[w]); A = an.act[w] == 1
        pt[g:g + F] += wgt * (A & (lab[w] == 1)).any(1)
        po[g:g + F] += wgt * (A & (lab[w] == -1)).any(1)
        cov[g:g + F] += wgt
    t, o = pt / np.maximum(cov, 1e-6) >= 0.5, po / np.maximum(cov, 1e-6) >= 0.5
    return t, o, float(t.sum()) * STEP / SR


def _curve(flags: np.ndarray, n: int) -> np.ndarray:
    """Bildweise 0/1 → Verlauf je Sample mit weichen Kanten."""
    x = np.repeat(flags.astype(np.float32), STEP)
    x = np.concatenate([np.zeros((FIELD - STEP) // 2, np.float32), x])   # ein Bild sieht FIELD Samples: auf seine Mitte legen
    x = audio.fit_length(x, n)
    k = max(3, int(EDGE_S * SR)) | 1
    return np.convolve(np.pad(x, k // 2, mode="edge"), np.hanning(k + 2)[1:-1] / np.hanning(k + 2)[1:-1].sum(), "valid")[:n].astype(np.float32)


def _unswap(s: np.ndarray, k: int, t: np.ndarray, o: np.ndarray) -> np.ndarray:
    """Gegenkontrolle in einem Fenster mit zwei Stimmen: Das Trennmodell vertauscht bei echten Aufnahmen gelegentlich, wer in
    welcher Teilstimme landet. Geprüft wird nur dort, wo eine Teilstimme allein trägt (Blöcke zu 0,4 s) – da ist die
    Segmentierung verlässlich: Trägt die gewählte Teilstimme allein, während laut Segmentierung nur andere sprechen, wird
    sie dort stumm; trägt die andere allein, während nur die Zielperson spricht, gilt dort die ganze Mischung.
    Wo beide Teilstimmen tragen, bleibt es beim Trennmodell."""
    W = s.shape[1]; B = int(VEIL_BLOCK_S * SR); nb = W // B
    e = (s[:, :nb * B] ** 2).reshape(2, nb, B).sum(2)
    own = np.ones(nb, np.float32); other = np.zeros(nb, np.float32)
    for b in range(nb):
        f = slice(b * B // STEP, (b + 1) * B // STEP)
        if e[:, b].max() < VEIL_LEVEL * e.max() or len(t[f]) == 0:
            continue
        only_o, only_t = float((o[f] & ~t[f]).mean()) > 0.8, float((t[f] & ~o[f]).mean()) > 0.8
        if only_o and e[k, b] > 10 * e[1 - k, b]:
            own[b] = 0.0
        elif only_t and e[1 - k, b] > 10 * e[k, b]:
            other[b] = 1.0
    if own.min() == 1.0 and other.max() == 0.0:
        return s[k]
    kern = np.hanning(int(0.05 * SR) | 1); kern /= kern.sum()
    up = lambda g: np.convolve(audio.fit_length(np.repeat(g, B), W), kern, "same").astype(np.float32)
    return s[k] * up(own) + s[1 - k] * up(other)


def target(an: Analysis, ref: np.ndarray, mix16: np.ndarray, gaps: bool = True) -> tuple[np.ndarray, float, float]:
    """Die Zielstimme über die ganze Stelle (16 kHz). Dazu: Sekunden, in denen sie spricht, und Sekunden Überlappung mit anderen.

    Spricht nur die Zielperson, gehört ihr der Ton ganz. Sprechen nur andere, gehört ihr nichts. Sprechen beide zugleich, kommt
    ihr Anteil aus dem Trennmodell: Von den zwei Teilstimmen zählt die, die dort laut ist, wo die Zielperson allein spricht
    (und leise, wo nur andere sprechen); lässt sich das nicht sagen, entscheidet der Stimmabdruck. Pausen (niemand spricht)
    bleiben mit gaps=True bei der Zielstimme – so pumpt der Raumton im Vordergrund-Modus nicht.
    """
    ref = _unit(np.asarray(ref, np.float32))
    n = an.frames
    mix = audio.fit_length(np.asarray(mix16, np.float32), n)
    t, o, secs = activity(an, ref)
    veil, _ = veiled(an)
    veil = veil[:len(t)] & (t | o)                                  # dort entscheidet das Trennmodell, nicht die Segmentierung
    solo_t, solo_o, both = _curve(t & ~o & ~veil, n), _curve(o & ~t & ~veil, n), _curve((t & o) | veil, n)
    none = np.clip(1.0 - solo_t - solo_o - both, 0.0, 1.0)
    out = mix * (solo_t + (none if gaps else 0.0))
    rivals = _rivals(an, ref)
    used = np.zeros(n, np.float32)                                  # wo in einer verdeckten Überlappung die Zielperson gefunden wurde
    if both.max() > 0:
        W = an.chunks.shape[2] if len(an.chunks) else 0
        est = np.zeros(n + W, np.float32); norm = np.zeros(n + W, np.float32)
        fade = np.hanning(W).astype(np.float32) + 1e-3 if W else None
        prev = None                                                 # (Anfang, gewählte Teilstimme) der vorigen Überlappung
        for c, a in enumerate(an.chunk_starts):
            a = int(a); s = an.chunks[c].astype(np.float32)
            b = min(a + W, n)
            e = s[:, :b - a] ** 2
            st, so = solo_t[a:b], solo_o[a:b]
            score = np.zeros(2)
            for k in range(2):                                     # Anteil der Teilstimme an den Solo-Stellen der Zielperson minus an denen der anderen
                share_t = float((e[k] * st).sum() / ((e * st).sum() + 1e-9)) if st.sum() > 0.2 * SR else 0.5
                share_o = float((e[k] * so).sum() / ((e * so).sum() + 1e-9)) if so.sum() > 0.2 * SR else 0.5
                score[k] = share_t - share_o
            if abs(score[0] - score[1]) < 0.3:                      # keine klaren Solo-Stellen im Fenster: Stimmabdruck
                sims = an.chunk_emb[c] @ ref
                score = score + (sims - sims.mean())
            if abs(score[0] - score[1]) < 0.1 and prev is not None and prev[0] + W > a:    # immer noch offen: Fortsetzung der vorigen Überlappung
                m = prev[0] + W - a
                cc = [abs(float(prev[1][-m:] @ s[k][:m])) for k in range(2)]
                score = np.array(cc)
            k = int(np.argmax(score))
            prev = (a, s[k])
            pick = s[k]
            hid = veil[a // STEP:(a + W) // STEP + 1]
            if hid.any():
                pick = _unswap(s, k, t[a // STEP:(a + W) // STEP + 1], o[a // STEP:(a + W) // STEP + 1])
                # verdeckte Überlappung: Die gewählte Teilstimme zählt nur, wenn ihr Abdruck zur Zielperson passt – sonst
                # sprechen dort zwei andere, und die Zielperson bekommt nichts.
                sim = float(an.chunk_emb[c, k] @ ref)
                ok = sim >= FLOOR and all(sim >= float(an.chunk_emb[c, k] @ r) for r in rivals)
                h = audio.fit_length(np.repeat(hid.astype(np.float32), STEP), W)
                if ok:
                    used[a:min(a + W, n)] = np.maximum(used[a:min(a + W, n)], h[:min(a + W, n) - a])
                else:
                    pick = s[k] * (1.0 - h)
            est[a:a + W] += pick * fade; norm[a:a + W] += fade
        est = (est / np.maximum(norm, 1e-3))[:n]
        covered = norm[:n] > 1e-3
        out += both * np.where(covered, est, 0.5 * mix)             # Überlappung ohne getrenntes Fenster (sollte nicht vorkommen): halbe Mischung
    secs = float((t & ~veil).sum()) * STEP / SR + float(used.sum()) / SR
    return out.astype(np.float32), secs, float(((t & o) | veil).sum()) * STEP / SR


def mask(mix16: np.ndarray, tgt16: np.ndarray, sr: int, frames: int) -> np.ndarray:
    """Anteil der Zielstimme je Zeit-Frequenz-Punkt des Originals, im STFT-Raster von remix().

    Unter 7,5 kHz das Verhältnis Zielstimme zu Mischung als komplexe Zahl (Betrag und Phasenlage): So kommt die Zielstimme
    des Trennmodells unverfälscht ins Ergebnis. Eine reine Lautstärkemaske kostete gemessen bis zu 4,5 dB und klingt in
    Überlappungen gurgelnd. Darüber kennt das Modell nichts; dort gilt je Zeitpunkt der mittlere Energieanteil aus
    2–7,5 kHz (0..1) – Zischlaute folgen so der Person, die gerade spricht.
    """
    n_fft, hop = _grid(sr)
    t = audio.fit_length(audio.resample(tgt16, SR, sr), frames)
    m = audio.fit_length(audio.resample(mix16, SR, sr), frames)
    Tc = stft(t, sr, nperseg=n_fft, noverlap=n_fft - hop)[2]
    Xc = stft(m, sr, nperseg=n_fft, noverlap=n_fft - hop)[2]
    T = np.abs(Tc) ** 2
    R = np.abs(Xc - Tc) ** 2
    W = T / (T + R + 1e-12)                                          # Energieanteil 0..1
    M = Tc * np.conj(Xc) / (np.abs(Xc) ** 2 + 1e-10)
    big = np.abs(M) > 1.5                                            # wo die Mischung fast null ist, nicht aufblasen
    M[big] *= 1.5 / np.abs(M[big])
    M = M.astype(np.complex64)
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    hi = f > 7500.0
    if hi.any():
        band = (f >= 2000.0) & (f <= 7500.0)
        w = (T + R)[band]
        M[hi] = ((W[band] * w).sum(0) / (w.sum(0) + 1e-12))[None, :]
    return M


def _grid(sr: int) -> tuple[int, int]:
    n_fft = 1 << int(round(np.log2(sr * 0.04)))       # rund 40 ms: 2048 bei 48 kHz
    return n_fft, n_fft // 4


def remix(src: np.ndarray, M: np.ndarray, sr: int, rest_gain: float, replacement: np.ndarray | None = None) -> np.ndarray:
    """Neue Mischung je Kanal: Zielstimme + rest_gain × Rest. src: (Frames, Kanäle). rest_gain 0 = nur die Zielstimme.

    Mit replacement (mono, gleiche Länge) tritt dieser Ton an die Stelle der Zielstimme – für „nur diese Person verfremden“.
    """
    n_fft, hop = _grid(sr)
    out = np.empty_like(src, dtype=np.float32)
    for c in range(src.shape[1]):
        X = stft(src[:, c], sr, nperseg=n_fft, noverlap=n_fft - hop)[2]
        if replacement is None:
            y = istft(X * (M + rest_gain * (1.0 - M)), sr, nperseg=n_fft, noverlap=n_fft - hop)[1]
        else:
            y = istft(X * (rest_gain * (1.0 - M)), sr, nperseg=n_fft, noverlap=n_fft - hop)[1]
        out[:, c] = audio.fit_length(y.astype(np.float32), len(src))
    if replacement is not None:
        out += audio.fit_length(replacement.astype(np.float32), len(src))[:, None]
    return out


def target_fullband(src_mono: np.ndarray, M: np.ndarray, sr: int) -> np.ndarray:
    """Die Zielstimme allein in voller Bandbreite (mono) – Eingang für die Stimmumwandlung."""
    return remix(src_mono[:, None], M, sr, 0.0)[:, 0]
