"""Sprache der Oberfläche: Deutsch oder Englisch.

Die App meldet ihre Sprache (PUT /v1/settings/language); danach formuliert der Dienst alle Meldungen, Warnungen,
Stimmenbeschreibungen und Dokumente in dieser Sprache. Jede Meldung steht als Paar direkt im Code: T("deutsch", "english").
Meldungen entstehen zum Zeitpunkt des Ereignisses; wer die Sprache mitten in einem Auftrag wechselt, sieht ältere Hinweise
noch in der alten Sprache. Fehlerkennungen (code) sind sprachunabhängig.
"""
from __future__ import annotations

LANGUAGES = ("de", "en")
_current = "de"


def set_language(lang: str) -> None:
    global _current
    if lang not in LANGUAGES:
        raise ValueError(lang)
    _current = lang


def language() -> str:
    return _current


def T(de: str, en: str) -> str:
    """Der Text in der aktuellen Sprache der Oberfläche."""
    return en if _current == "en" else de
