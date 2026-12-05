"""Rechenwerke: Stimmumwandlung (Weg A), Spracherkennung und Sprachsynthese (Weg B)."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, Protocol
import numpy as np

Progress = Callable[[float], None]      # 0..1 innerhalb des Rechenschritts
Cancelled = Callable[[], bool]


@dataclass
class Segment:
    """Ein erkannter Satz mit Zeiten in Sekunden relativ zum Selektionsanfang."""
    start: float
    end: float
    text: str


@dataclass
class Voice:
    id: str
    name: str
    gender: str = ""                    # „w“ oder „m“
    description: str = ""
    path: str = field(default="", repr=False)
    age: str = ""                       # frei; die ausgelieferten Stimmen nennen kein Alter
    origin: str = ""                    # woher die Aufnahme stammt (Herkunftsnachweis)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "gender": self.gender, "age": self.age, "description": self.description,
                "origin": self.origin, "preview": f"/v1/voices/{self.id}/preview"}


class VoiceConverter(Protocol):
    sample_rate: int
    def convert(self, mono: np.ndarray, voice: Voice, progress: Progress, cancelled: Cancelled) -> np.ndarray: ...


class Recognizer(Protocol):
    sample_rate: int
    def transcribe(self, mono16k: np.ndarray, progress: Progress, cancelled: Cancelled) -> list[Segment]: ...


class Synthesizer(Protocol):
    sample_rate: int
    def synthesize(self, text: str, voice: Voice, progress: Progress, cancelled: Cancelled, style: dict | None = None) -> np.ndarray:
        """style: {"lebendigkeit": 0..1, "ausdruck": 0..1} aus den Einstellungen; None = Vorgabe."""
