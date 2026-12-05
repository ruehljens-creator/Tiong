"""Rechenwerke für Tests: schnell, deterministisch, ohne Modelle."""
from __future__ import annotations
import numpy as np
from . import Segment, Voice
from .. import errors


class FakeConverter:
    sample_rate = 24000
    def __init__(self): self.seen_voice = None; self.block = None; self.similarity = 0.1; self.result = None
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
    def transcribe(self, mono16k, progress, cancelled):
        progress(1.0)
        return [Segment(i * 2.0, i * 2.0 + 1.8, p) for i, p in enumerate(self.sentences)]


class FakeSynthesizer:
    sample_rate = 24000
    def __init__(self, seconds_per_char=0.06): self.spc = seconds_per_char; self.texts = []; self.similarity = 0.1; self.last_warnings = []
    def speaker_similarity(self, mono, voice, cancelled=None): return self.similarity
    def synthesize(self, text, voice, progress, cancelled, style=None):
        self.texts.append(text); self.style = style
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
