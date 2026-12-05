"""Debugprotokoll: ausführlich, aber nur die letzte Stunde.

Schreibt nach `debug.log` im Protokollordner, beginnt alle zehn Minuten eine neue Datei und löscht alles, was älter als eine Stunde
ist (auch wenn Tiong zwischendurch nichts schreibt). Inhalt: Schritte, Zeiten, Längen, Dehnfaktoren, PTSL-Befehle, Fehler mit
Aufrufkette. Nie Wortlaut, nie Spur- oder Sessionnamen, nie Audiodaten (Quellenschutz).
"""
from __future__ import annotations
import logging, threading, time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

KEEP_S = 60 * 60
NAME = "debug.log"


class LastHourHandler(TimedRotatingFileHandler):
    def __init__(self, log_dir: Path):
        log_dir.mkdir(parents=True, exist_ok=True)
        super().__init__(log_dir / NAME, when="M", interval=10, backupCount=6, encoding="utf-8")
        self.setLevel(logging.DEBUG)
        self.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)s %(name)s [%(threadName)s]: %(message)s", "%H:%M:%S"))
        prune(log_dir)

    def doRollover(self):
        super().doRollover()
        prune(Path(self.baseFilename).parent)


def prune(log_dir: Path, now: float | None = None) -> None:
    """Löscht Teildateien, deren letzter Eintrag älter als eine Stunde ist; die laufende Datei wird geleert, wenn sie so alt ist."""
    limit = (now or time.time()) - KEEP_S
    for p in log_dir.glob(NAME + "*"):
        try:
            if p.stat().st_mtime >= limit:
                continue
            if p.name == NAME:
                p.open("w").close()
            else:
                p.unlink()
        except OSError:
            pass


def install(log_dir: Path) -> LastHourHandler:
    h = LastHourHandler(log_dir)
    lg = logging.getLogger("tiong")
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)

    def sweep():
        while True:
            time.sleep(300)
            prune(log_dir)
    threading.Thread(target=sweep, name="debuglog-aufraeumen", daemon=True).start()
    return h
