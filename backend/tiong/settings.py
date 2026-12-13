"""Dauerhafte Einstellungen und das Protokoll sicherheitsrelevanter Schaltvorgänge (MCP)."""
from __future__ import annotations
import json, os, threading, time
from pathlib import Path
from . import errors, i18n
from .i18n import T

def mcp_warning() -> str:
    return T("Achtung: Der MCP-Server ist noch aus. Wenn du ihn einschaltest, kann ein anderes Programm Tiong steuern, zum Beispiel ein "
             "Sprachassistent. Was Tiong diesem Programm mitteilt, kann den Rechner verlassen, wenn das Programm nicht vollständig lokal "
             "arbeitet. Schalte den MCP-Server nur ein, wenn du weißt, welches Programm sich verbindet.",
             "Caution: The MCP server is still off. If you turn it on, another program can control Tiong, for example a voice "
             "assistant. Whatever Tiong tells that program can leave this computer if the program does not work entirely locally. "
             "Only turn on the MCP server if you know which program will connect.")


def mcp_content_warning() -> str:
    return T("Achtung: Die Stufe „Inhalte“ ist noch aus. Wenn du sie einschaltest, gibt Tiong den Wortlaut des Transkripts und die Namen von Session und Spuren an das "
             "verbundene Programm heraus; es darf den Text dann auch ändern und freigeben. Der Wortlaut ist so schutzbedürftig wie das Original. Bestätige nur, wenn der "
             "Assistent nachweislich vollständig auf diesem Rechner läuft und nichts ins Netz sendet.",
             "Caution: The “Content” level is still off. If you turn it on, Tiong hands the wording of the transcript and the names of the session and tracks "
             "to the connected program; it may then also change and approve the text. The wording needs as much protection as the original. Only confirm if the "
             "assistant demonstrably runs entirely on this computer and sends nothing to the network.")


def mcp_dialog() -> dict:
    return {"title": T("MCP-Server einschalten?", "Turn on the MCP server?"), "confirm_label": T("Einschalten", "Turn on"),
            "cancel_label": T("Aus lassen", "Keep off")}


def mcp_content_dialog() -> dict:
    return {"title": T("Wortlaut an das verbundene Programm herausgeben?", "Hand the wording to the connected program?"),
            "confirm_label": T("Herausgeben erlauben", "Allow"), "cancel_label": T("Nicht erlauben", "Don’t allow")}


DEFAULTS = {"ui_language": "de", "mcp_enabled": False, "mcp_level": "steuerung", "appearance": "system", "pronunciation": {}, "favorite_voices": [], "speech": {"lebendigkeit": 0.5, "ausdruck": 0.5}, "handle_s": 1.0}
HANDLE_MAX_S = 5.0                 # Überhang (Handles) vor und hinter der Markierung, in Sekunden
APPEARANCES = {"system": (("Wie das System", "Folgt den macOS-Einstellungen für Kontrast und Farbdarstellung."),
                          ("Same as system", "Follows the macOS settings for contrast and color.")),
               "standard": (("Standard", "Die normale Darstellung."), ("Standard", "The normal appearance.")),
               "rot_gruen": (("Für Rot-Grün-Sehschwäche", "Zustände unterscheiden sich durch Blau, Orange, Form und Text statt durch Rot und Grün."),
                             ("For red-green color blindness", "States differ by blue, orange, shape and text instead of red and green.")),
               "hoher_kontrast": (("Hoher Kontrast", "Schwarz, Weiß und kräftige Ränder; keine Information nur über Farbe."),
                                  ("High contrast", "Black, white and strong borders; no information through color alone."))}


def appearances() -> list[dict]:
    """Darstellungen mit Namen und Beschreibung in der Sprache der Oberfläche."""
    i = 1 if i18n.language() == "en" else 0
    return [{"id": k, "name": v[i][0], "description": v[i][1]} for k, v in APPEARANCES.items()]
MAX_PRONUNCIATIONS = 500
MAX_FAVORITES = 200


def _ids(raw) -> list[str]:
    """Kennungen von Lieblingsstimmen: nur gültige Kennungen, ohne Doppelte, in der gegebenen Reihenfolge."""
    from .voices import ID
    out = []
    for v in raw[:MAX_FAVORITES]:
        if isinstance(v, str) and ID.fullmatch(v) and v not in out:
            out.append(v)
    return out


def _unit(v, default: float) -> float:
    """Reglerwert 0 bis 1; alles andere fällt auf die Vorgabe zurück."""
    return round(float(v), 3) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= v <= 1.0 else default


class Settings:
    def __init__(self, path: Path, audit_log: Path):
        self.path, self.audit_log = path, audit_log
        self._lock = threading.Lock()
        self.data = dict(DEFAULTS)
        if path.exists():
            try:
                self.data.update(self._valid(json.loads(path.read_text(encoding="utf-8"))))
            except (ValueError, OSError):
                pass                                # beschädigte Datei: sichere Vorgaben, MCP bleibt aus
        i18n.set_language(self.data["ui_language"])
        if self.data["mcp_enabled"]:                # nie unbemerkt: ein beim Start aktiver MCP-Server steht im Protokoll
            self.audit(f"Dienst gestartet, MCP ist eingeschaltet (Stufe {self.data['mcp_level']})")

    @staticmethod
    def _valid(raw) -> dict:
        """Nur Werte mit richtigem Typ übernehmen. Alles andere fällt auf die sichere Vorgabe zurück."""
        out = {}
        if not isinstance(raw, dict):
            return out
        if raw.get("mcp_enabled") is True and raw.get("mcp_level") in ("steuerung", "inhalte"):
            out.update(mcp_enabled=True, mcp_level=raw["mcp_level"])
        if raw.get("ui_language") in i18n.LANGUAGES:
            out["ui_language"] = raw["ui_language"]
        if raw.get("appearance") in APPEARANCES:
            out["appearance"] = raw["appearance"]
        if isinstance(raw.get("pronunciation"), dict):
            out["pronunciation"] = {str(k)[:80]: str(v)[:200] for k, v in list(raw["pronunciation"].items())[:MAX_PRONUNCIATIONS]}
        if isinstance(raw.get("favorite_voices"), list):
            out["favorite_voices"] = _ids(raw["favorite_voices"])
        h = raw.get("handle_s")
        if isinstance(h, (int, float)) and not isinstance(h, bool) and 0.0 <= h <= HANDLE_MAX_S:
            out["handle_s"] = round(float(h), 1)
        sp = raw.get("speech")
        if isinstance(sp, dict):
            out["speech"] = {k: _unit(sp.get(k), DEFAULTS["speech"][k]) for k in DEFAULTS["speech"]}
        return out

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".neu")          # atomar und nur für den eigenen Benutzer lesbar (Wörterbuch kann Eigennamen enthalten)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.data, ensure_ascii=False, indent=1))
        os.replace(tmp, self.path)

    def audit(self, event: str):
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.audit_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {event}\n")

    def mcp(self) -> dict:
        on, level = self.data["mcp_enabled"], self.data["mcp_level"]
        text = T("MCP-Server ist aus.", "The MCP server is off.") if not on else (
            T("MCP-Server ist an, Stufe Steuerung: Ein anderes Programm kann Tiong bedienen. Es bekommt keinen Wortlaut und keine Namen von Session und Spuren.",
              "The MCP server is on, level Control: another program can operate Tiong. It gets no wording and no session or track names.")
            if level == "steuerung" else
            T("MCP-Server ist an, Stufe Inhalte: Ein anderes Programm kann Tiong bedienen, den Wortlaut lesen, ändern und freigeben und sieht die Namen von Session und Spuren.",
              "The MCP server is on, level Content: another program can operate Tiong, read, change and approve the wording, and sees the session and track names."))
        return {"enabled": on, "level": level, "state_text": text, "severity": "warnung" if on else "info",
                "warning": {"text": mcp_warning(), **mcp_dialog()}, "content_warning": {"text": mcp_content_warning(), **mcp_content_dialog()}}

    def set_mcp(self, enabled: bool, level: str, warning_acknowledged: bool, content_warning_acknowledged: bool) -> dict:
        """Einschalten nur mit bestätigtem Warnhinweis; die Stufe „Inhalte“ braucht ihren eigenen. Ausschalten geht immer."""
        if level not in ("steuerung", "inhalte"):
            raise errors.TiongError("stufe_unbekannt", T("Diese MCP-Stufe gibt es nicht. Möglich sind „steuerung“ und „inhalte“.",
                                                      "This MCP level does not exist. Possible values are “steuerung” and “inhalte”."), 400)
        with self._lock:
            if not enabled:
                if self.data["mcp_enabled"]: self.audit("MCP ausgeschaltet")
                self.data.update(mcp_enabled=False, mcp_level="steuerung"); self._save()
                return self.mcp()
            if not self.data["mcp_enabled"] and not warning_acknowledged:
                raise errors.TiongError("warnhinweis_nicht_bestaetigt", mcp_warning(), 428)
            if level == "inhalte" and self.data["mcp_level"] != "inhalte" and not content_warning_acknowledged:
                raise errors.TiongError("inhalte_warnhinweis_nicht_bestaetigt", mcp_content_warning(), 428)
            if (self.data["mcp_enabled"], self.data["mcp_level"]) != (True, level):
                self.audit(f"MCP eingeschaltet, Stufe {level}, Warnhinweis bestätigt")      # erst protokollieren, dann schalten
            self.data.update(mcp_enabled=True, mcp_level=level); self._save()
            return self.mcp()

    def set_appearance(self, value: str) -> str:
        if value not in APPEARANCES:
            raise errors.TiongError("darstellung_unbekannt", T("Diese Darstellung gibt es nicht. Möglich sind: ", "This appearance does not exist. Possible values: ")
                                    + ", ".join(APPEARANCES) + ".", 400)
        with self._lock:
            self.data["appearance"] = value; self._save()
        return value

    def set_pronunciation(self, mapping: dict) -> dict:
        if len(mapping) > MAX_PRONUNCIATIONS:
            raise errors.invalid(T(f"Das Aussprache-Wörterbuch fasst höchstens {MAX_PRONUNCIATIONS} Einträge.",
                                    f"The pronunciation dictionary holds at most {MAX_PRONUNCIATIONS} entries."))
        clean = {}
        for k, v in mapping.items():
            k, v = " ".join(str(k).split())[:80], " ".join(str(v).split())[:200]
            if not k and not v:
                continue
            if not k or not v:
                raise errors.invalid(T("Im Aussprache-Wörterbuch braucht jeder Eintrag ein Wort und eine Aussprache. Bitte fülle beide Felder oder entferne den Eintrag.",
                                   "Every entry in the pronunciation dictionary needs a word and a pronunciation. Please fill in both fields or remove the entry."))
            if k.lower() in {c.lower() for c in clean}:
                raise errors.invalid(T(f"Das Wort „{k}“ steht mehrfach im Aussprache-Wörterbuch. Bitte entferne einen der Einträge.",
                                   f"The word “{k}” appears more than once in the pronunciation dictionary. Please remove one of the entries."))
            clean[k] = v
        with self._lock:
            self.data["pronunciation"] = clean; self._save()
        return clean

    def set_language(self, lang: str) -> str:
        """Sprache der Oberfläche; bestimmt die Sprache aller Meldungen und Dokumente des Dienstes."""
        if lang not in i18n.LANGUAGES:
            raise errors.invalid(T("Diese Sprache gibt es nicht. Möglich sind „de“ und „en“.", "This language is not available. Possible values are “de” and “en”."))
        with self._lock:
            self.data["ui_language"] = lang; i18n.set_language(lang); self._save()
        return lang

    def set_speech(self, lebendigkeit: float, ausdruck: float) -> dict:
        """Klang der Sprachsynthese in Weg B (Regler 0 bis 1, Vorgabe 0,5)."""
        with self._lock:
            self.data["speech"] = {"lebendigkeit": round(lebendigkeit, 3), "ausdruck": round(ausdruck, 3)}; self._save()
        return dict(self.data["speech"])

    def set_handles(self, seconds: float) -> float:
        """Überhang (Handles): so viel mehr bearbeitet Tiong vor und hinter der Markierung (nicht beim Merken einer Referenz)."""
        if not 0.0 <= seconds <= HANDLE_MAX_S:
            raise errors.invalid(T(f"Der Überhang liegt zwischen 0 und {HANDLE_MAX_S:.0f} Sekunden.",
                                    f"The handle length is between 0 and {HANDLE_MAX_S:.0f} seconds."))
        with self._lock:
            self.data["handle_s"] = round(float(seconds), 1); self._save()
        return self.data["handle_s"]

    def set_favorites(self, ids: list) -> list[str]:
        """Merkliste der Lieblingsstimmen. Unbekannte Kennungen schaden nicht; die Liste nennt nur Stimmen, keine Inhalte."""
        if len(ids) > MAX_FAVORITES:
            raise errors.invalid(T(f"Es lassen sich höchstens {MAX_FAVORITES} Stimmen als Favorit markieren.",
                                    f"At most {MAX_FAVORITES} voices can be marked as favorites."))
        from .voices import ID
        if not all(isinstance(i, str) and ID.fullmatch(i) for i in ids):
            raise errors.invalid(T("Die Favoritenliste enthält eine ungültige Stimmkennung.", "The list of favorites contains an invalid voice ID."))
        clean = _ids(ids)
        with self._lock:
            self.data["favorite_voices"] = clean; self._save()
        return clean
