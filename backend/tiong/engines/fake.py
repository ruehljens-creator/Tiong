"""Rechenwerke für Tests: schnell, deterministisch, ohne Modelle."""
from __future__ import annotations
import numpy as np
from . import Segment, Voice
from .. import errors


class FakeConverter:
    sample_rate = 24000
    def __init__(self):
        self.seen_voice = None; self.block = None; self.similarity = 0.1; self.result = None
        self.people = 2; self.ref_speaker = 0; self.analyzed = 0
    # Stimme freistellen, nachrechenbar: Person 0 spricht in der ersten Hälfte der Stelle, Person 1 in der zweiten, in der Mitte
    # eine halbe Sekunde beide zugleich. Das „Trennmodell“ gibt Person 0 drei Viertel der Mischung, Person 1 ein Viertel.
    def _emb(self, k):
        e = np.zeros(8, np.float32); e[k] = 1.0
        return e
    def embed(self, mono16): return self._emb(self.ref_speaker)
    def analyze(self, mono16, progress, cancelled):
        SR, STEP, F, WIN, HOP, W = 16000, 270, 589, 160000, 80000, 96000
        n = len(mono16); self.analyzed += 1
        pad = (-(n - WIN) % HOP) if n > WIN else WIN - n
        x = np.concatenate([np.asarray(mono16, np.float32), np.zeros(pad, np.float32)])
        starts = list(range(0, len(x) - WIN + 1, HOP))
        mid = n // 2 // STEP; q = SR // 4 // STEP                    # Wechsel in der Mitte, je eine Viertelsekunde Überlappung davor und danach
        act = np.zeros((len(starts), F, 3), np.uint8); pieces, emb = [], []
        for w, a in enumerate(starts):
            if self.block: self.block.wait(5)
            if cancelled(): raise errors.cancelled()
            g = np.arange(F) + int(round(a / STEP)); live = g < n // STEP
            on = [live & (g < mid + q), live & (g >= mid - q)] if self.people > 1 else [live, live & False]
            for l in range(2):
                act[w, :, l] = on[l]
                solo = np.nonzero(on[l] & ~on[1 - l])[0]
                for f0 in range(int(solo[0]), int(solo[-1]) + 1, 3 * SR // STEP) if len(solo) else []:
                    f1 = min(f0 + 3 * SR // STEP, int(solo[-1]) + 1)
                    if f1 - f0 >= SR // STEP: pieces.append((w, l, f0, f1)); emb.append(self._emb(l))
            progress((w + 1) / len(starts))
        cs = [int(np.clip(mid * STEP - W // 2, 0, len(x) - W))] if self.people > 1 else []
        share = np.where(np.arange(len(x)) < (mid - q) * STEP, 1.0, np.where(np.arange(len(x)) < (mid + q) * STEP, 0.75, 0.0)).astype(np.float32)
        chunks = np.array([[x[c:c + W] * share[c:c + W], x[c:c + W] * (1 - share[c:c + W])] for c in cs], np.float16).reshape(-1, 2, W)   # allein: ganz, zugleich: 3/4 zu 1/4
        return {"act": act, "win_frames": np.array([int(round(a / STEP)) for a in starts]), "pieces": np.array(pieces, np.int32).reshape(-1, 4),
                "piece_emb": np.array(emb, np.float32).reshape(-1, 8), "chunk_starts": np.array(cs, np.int64), "chunks": chunks,
                "chunk_emb": np.array([[self._emb(0), self._emb(1)] for _ in cs], np.float32).reshape(-1, 2, 8), "frames": n}
    def denoise(self, mono48):
        """Editor: „Geräusch“ ist hier alles über 4 kHz – nachrechenbar."""
        X = np.fft.rfft(np.asarray(mono48, np.float64))
        X[np.fft.rfftfreq(len(mono48), 1 / 48000) > 4000] = 0
        return np.fft.irfft(X, len(mono48)).astype(np.float32)
    def speaker_similarity(self, mono, voice, cancelled=None): return self.similarity
    def convert(self, mono, voice: Voice, progress, cancelled):
        self.seen_voice = voice
        for i in range(10):
            if self.block: self.block.wait(5)
            if cancelled(): raise errors.cancelled()
            progress((i + 1) / 10)
        if self.result is not None: return self.result(mono)
        return (-0.5 * mono).astype(np.float32)          # klar unterscheidbar vom Original, gleiche Länge


class FakeRecognizer:
    sample_rate = 16000
    def __init__(self, sentences=("Das ist ein Test.", "Am 3. März waren es 12 Leute.")): self.sentences = list(sentences)
    def transcribe(self, mono16k, progress, cancelled, language=None):
        self.language = language
        progress(1.0)
        return [Segment(i * 2.0, i * 2.0 + 1.8, p) for i, p in enumerate(self.sentences)]


class FakeSynthesizer:
    sample_rate = 24000
    def __init__(self, seconds_per_char=0.06): self.spc = seconds_per_char; self.texts = []; self.similarity = 0.1; self.last_warnings = []
    def speaker_similarity(self, mono, voice, cancelled=None): return self.similarity
    def synthesize(self, text, voice, progress, cancelled, style=None, language="de"):
        self.texts.append(text); self.style = style; self.language = language
        if cancelled(): raise errors.cancelled()
        n = int(len(text) * self.spc * self.sample_rate)
        t = np.arange(n) / self.sample_rate
        progress(1.0)
        return (0.2 * np.sin(2 * np.pi * 330 * t)).astype(np.float32)


class FakeEngine(FakeConverter, FakeSynthesizer):
    """Beides in einem, für den Rechenprozess (worker.py). Mit delay rechnet convert() so lange, mit crash stirbt der Prozess."""
    def __init__(self, delay: float = 0.0, crash: bool = False, fail: bool = False, broken: bool = False, dial: bool = False, sim_delay: float = 0.0):
        FakeConverter.__init__(self); FakeSynthesizer.__init__(self)
        self.delay, self.crash, self.fail, self.dial, self.sim_delay = delay, crash, fail, dial, sim_delay
        if broken: raise ImportError("Bibliothek fehlt")
    def speaker_similarity(self, mono, voice, cancelled=None):
        import socket, time
        time.sleep(self.sim_delay)
        if self.dial:                                    # eine Bibliothek, die „nach Hause telefoniert“ (Dokumentationsadresse, UDP sendet nichts)
            try: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).connect(("192.0.2.1", 9))
            except OSError: pass
        return self.similarity
    def convert(self, mono, voice, progress, cancelled):
        import os, time
        progress(0.5)
        if self.crash: os._exit(9)
        if self.fail: raise ValueError("geheimer Wortlaut darf nicht nach außen")
        time.sleep(self.delay)
        return FakeConverter.convert(self, mono, voice, progress, cancelled)


def core_limit() -> int:
    """Für den Test: das Limit für Speicherabbilder, wie es der Prozess sieht, in dem das Rechenwerk läuft."""
    import resource
    return resource.getrlimit(resource.RLIMIT_CORE)[0]


FakeEngine.core_limit = staticmethod(core_limit)
