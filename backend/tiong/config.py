"""Orte und Grenzen. Alles über Umgebungsvariablen überschreibbar, damit Tests und Installer eigene Pfade setzen können."""
from __future__ import annotations
import os, platform
from dataclasses import dataclass, field
from pathlib import Path


def _p(env: str, default: Path) -> Path:
    return Path(os.environ.get(env, str(default))).expanduser()


@dataclass
class Config:
    support_dir: Path = field(default_factory=lambda: _p("TIONG_SUPPORT_DIR", Path.home() / "Library/Application Support/Tiong"))
    temp_dir: Path = field(default_factory=lambda: _p("TIONG_TEMP_DIR", Path.home() / "Library/Caches/Tiong/jobs"))
    log_dir: Path = field(default_factory=lambda: _p("TIONG_LOG_DIR", Path.home() / "Library/Logs/Tiong"))
    host: str = "127.0.0.1"                       # nie 0.0.0.0
    port: int = int(os.environ.get("TIONG_PORT", "0"))     # 0 = freier Port je Start; die App liest ihn aus der Datei „api-endpoint“
    # Auf Intel teilt sich Tiong die CPU mit Pro Tools: höchstens die Hälfte der echten Kerne
    # (os.cpu_count() zählt Hyperthreads doppelt, deshalb ein Viertel).
    threads: int = int(os.environ.get("TIONG_THREADS", str(max(2, (os.cpu_count() or 8) // 4) if platform.machine() == "x86_64" else 4)))
    nice: int = int(os.environ.get("TIONG_NICE", "10"))
    stretch_min: float = 0.85                     # Weg B „auf Länge“: ab hier Hinweis, dass das Tempo hörbar verändert ist
    stretch_max: float = 1.18
    max_seconds: float = 600.0                    # längste Selektion je Auftrag (Speicherbedarf, versehentlich markierte Session)
    approval_timeout_s: float = 1800.0            # so lange wartet ein Transkript auf die Freigabe, dann wird es verworfen
    # Sperre „Original nie als Referenz“: ab dieser Ähnlichkeit der Sprecher-Einbettung gilt die Referenz als die Quelle selbst.
    # Gemessen: gleiche Aufnahme, anderer Ausschnitt 0,88–0,94; verschiedene Sprecher höchstens 0,66.
    same_speaker_threshold: float = 0.80
    editor_max_s: float = 300.0                   # längste Stelle im Editor (Ebenen im Arbeitsspeicher, rund 0,5 GB bei 5 Minuten)
    editor_timeout_s: float = 3600.0              # so lange bleibt eine Bearbeitung ohne Änderung offen, dann wird sie verworfen
    reference_timeout_s: float = 1800.0           # so lange bleibt eine gemerkte Referenzstimme (Stimmabdruck) im Speicher
    reference_min_s: float = 3.0                  # kürzer trägt kein Stimmabdruck
    reference_max_s: float = 30.0                 # mehr braucht die Referenz nicht

    @property
    def models_dir(self) -> Path: return _p("TIONG_MODELS_DIR", self.support_dir / "models")
    @property
    def voices_dir(self) -> Path: return _p("TIONG_VOICES_DIR", self.support_dir / "voices")
    @property
    def endpoint_file(self) -> Path: return self.support_dir / "api-endpoint"
    @property
    def settings_file(self) -> Path: return self.support_dir / "settings.json"
    @property
    def audit_log(self) -> Path: return self.log_dir / "audit.log"
