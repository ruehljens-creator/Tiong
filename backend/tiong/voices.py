"""Ersatzstimmen: Referenzaufnahmen aus dem Stimmen-Ordner (voices/<id>.wav plus optional <id>.json).

Stimmen kommen ausschließlich aus diesem Ordner. Über die API lässt sich kein beliebiges Audio als Referenz
einschleusen – so kann das Original nie zur Referenzstimme werden.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from .engines import Voice
from . import errors
from .i18n import T


ID = re.compile(r"[A-Za-z0-9_\-]{1,64}")


def list_voices(voices_dir: Path) -> list[Voice]:
    out = []
    if not voices_dir.is_dir():
        return out
    for wav in sorted(voices_dir.glob("*.wav")):
        if not ID.fullmatch(wav.stem) or wav.is_symlink() or not wav.is_file():     # kein Verweis aus dem Stimmen-Ordner hinaus
            continue
        meta = {}
        j = wav.with_suffix(".json")
        if j.is_file() and not j.is_symlink() and j.stat().st_size < 20_000:
            try: meta = json.loads(j.read_text(encoding="utf-8"))
            except ValueError: meta = {}
        if not isinstance(meta, dict): meta = {}
        s = lambda k, d="": str(meta.get(k, d))[:300]
        out.append(Voice(id=wav.stem, name=s("name", wav.stem), gender=s("gender"), description=s("description"), path=str(wav),
                         age=s("age"), origin=s("origin"),
                         english={k: s(k + "_en") for k in ("name", "description", "origin") if meta.get(k + "_en")}))
    # Anzeige-Reihenfolge: weibliche, dann männliche Stimmen, jeweils nach Kennung (weiblich_01, weiblich_02 …).
    return sorted(out, key=lambda v: (v.gender != "w", v.id))


PREVIEW_MAX_BYTES = 8_000_000


def preview(voices_dir: Path, voice_id: str) -> bytes:
    """Hörprobe einer Ersatzstimme: die Referenzaufnahme selbst. Nie etwas anderes als eine Datei aus dem Stimmen-Ordner."""
    p = Path(get_voice(voices_dir, voice_id).path)
    if p.stat().st_size > PREVIEW_MAX_BYTES:
        raise errors.TiongError("hoerprobe_zu_gross", T("Die Hörprobe dieser Stimme ist zu groß. Bitte wende dich an die Technik.",
                                                         "The preview of this voice is too large. Please contact your technical support."), 413)
    data = p.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise errors.TiongError("hoerprobe_ungueltig", T("Die Hörprobe dieser Stimme ist keine gültige Tondatei. Bitte wende dich an die Technik.",
                                                           "The preview of this voice is not a valid audio file. Please contact your technical support."), 422)
    return data


def get_voice(voices_dir: Path, voice_id: str) -> Voice:
    if not ID.fullmatch(voice_id or ""):
        raise errors.TiongError("stimme_unbekannt", "Diese Stimme gibt es nicht.", 404)
    for v in list_voices(voices_dir):
        if v.id == voice_id:
            return v
    raise errors.TiongError("stimme_unbekannt", T(f"Die Stimme „{voice_id}“ ist nicht installiert.", f"The voice “{voice_id}” is not installed."), 404)
