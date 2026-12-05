"""Dauerhafte Einstellungen und das Protokoll sicherheitsrelevanter Schaltvorgänge (MCP)."""
from __future__ import annotations
import json, os, threading, time
from pathlib import Path
from . import errors

MCP_WARNING = ("Achtung: Der MCP-Server ist noch aus. Wenn du ihn einschaltest, kann ein anderes Programm Tiong steuern, zum Beispiel ein "
               "Sprachassistent. Was Tiong diesem Programm mitteilt, kann den Rechner verlassen, wenn das Programm nicht vollständig lokal "
               "arbeitet. Schalte den MCP-Server nur ein, wenn du weißt, welches Programm sich verbindet.")
MCP_CONTENT_WARNING = ("Achtung: Die Stufe „Inhalte“ ist noch aus. Wenn du sie einschaltest, gibt Tiong den Wortlaut des Transkripts und die Namen von Session und Spuren an das "
                       "verbundene Programm heraus; es darf den Text dann auch ändern und freigeben. Der Wortlaut ist so schutzbedürftig wie das Original. Bestätige nur, wenn der "
                       "Assistent nachweislich vollständig auf diesem Rechner läuft und nichts ins Netz sendet.")
MCP_DIALOG = {"title": "MCP-Server einschalten?", "confirm_label": "Einschalten", "cancel_label": "Aus lassen"}
MCP_CONTENT_DIALOG = {"title": "Wortlaut an das verbundene Programm herausgeben?", "confirm_label": "Herausgeben erlauben", "cancel_label": "Nicht erlauben"}
DEFAULTS = {"mcp_enabled": False, "mcp_level": "steuerung", "appearance": "system", "pronunciation": {}, "favorite_voices": [], "speech": {"lebendigkeit": 0.5, "ausdruck": 0.5}}
APPEARANCES = {"system": ("Wie das System", "Folgt den macOS-Einstellungen für Kontrast und Farbdarstellung."),
               "standard": ("Standard", "Die normale Darstellung."),
               "rot_gruen": ("Für Rot-Grün-Sehschwäche", "Zustände unterscheiden sich durch Blau, Orange, Form und Text statt durch Rot und Grün."),
               "hoher_kontrast": ("Hoher Kontrast", "Schwarz, Weiß und kräftige Ränder; keine Information nur über Farbe.")}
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
        if raw.get("appearance") in APPEARANCES:
            out["appearance"] = raw["appearance"]
        if isinstance(raw.get("pronunciation"), dict):
            out["pronunciation"] = {str(k)[:80]: str(v)[:200] for k, v in list(raw["pronunciation"].items())[:MAX_PRONUNCIATIONS]}
        if isinstance(raw.get("favorite_voices"), list):
            out["favorite_voices"] = _ids(raw["favorite_voices"])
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
        text = "MCP-Server ist aus." if not on else ("MCP-Server ist an, Stufe Steuerung: Ein anderes Programm kann Tiong bedienen. Es bekommt keinen Wortlaut und keine Namen von Session und Spuren."
                                                     if level == "steuerung" else "MCP-Server ist an, Stufe Inhalte: Ein anderes Programm kann Tiong bedienen, den Wortlaut lesen, ändern und freigeben und sieht die Namen von Session und Spuren.")
        return {"enabled": on, "level": level, "state_text": text, "severity": "warnung" if on else "info",
                "warning": {"text": MCP_WARNING, **MCP_DIALOG}, "content_warning": {"text": MCP_CONTENT_WARNING, **MCP_CONTENT_DIALOG}}

    def set_mcp(self, enabled: bool, level: str, warning_acknowledged: bool, content_warning_acknowledged: bool) -> dict:
        """Einschalten nur mit bestätigtem Warnhinweis; die Stufe „Inhalte“ braucht ihren eigenen. Ausschalten geht immer."""
        if level not in ("steuerung", "inhalte"):
            raise errors.TiongError("stufe_unbekannt", "Diese MCP-Stufe gibt es nicht. Möglich sind „steuerung“ und „inhalte“.", 400)
        with self._lock:
            if not enabled:
                if self.data["mcp_enabled"]: self.audit("MCP ausgeschaltet")
                self.data.update(mcp_enabled=False, mcp_level="steuerung"); self._save()
                return self.mcp()
            if not self.data["mcp_enabled"] and not warning_acknowledged:
                raise errors.TiongError("warnhinweis_nicht_bestaetigt", MCP_WARNING, 428)
            if level == "inhalte" and self.data["mcp_level"] != "inhalte" and not content_warning_acknowledged:
                raise errors.TiongError("inhalte_warnhinweis_nicht_bestaetigt", MCP_CONTENT_WARNING, 428)
            if (self.data["mcp_enabled"], self.data["mcp_level"]) != (True, level):
                self.audit(f"MCP eingeschaltet, Stufe {level}, Warnhinweis bestätigt")      # erst protokollieren, dann schalten
            self.data.update(mcp_enabled=True, mcp_level=level); self._save()
            return self.mcp()

    def set_appearance(self, value: str) -> str:
        if value not in APPEARANCES:
            raise errors.TiongError("darstellung_unbekannt", "Diese Darstellung gibt es nicht. Möglich sind: " + ", ".join(APPEARANCES) + ".", 400)
        with self._lock:
            self.data["appearance"] = value; self._save()
        return value

    def set_pronunciation(self, mapping: dict) -> dict:
        if len(mapping) > MAX_PRONUNCIATIONS:
            raise errors.invalid(f"Das Aussprache-Wörterbuch fasst höchstens {MAX_PRONUNCIATIONS} Einträge.")
        clean = {}
        for k, v in mapping.items():
            k, v = " ".join(str(k).split())[:80], " ".join(str(v).split())[:200]
            if not k and not v:
                continue
            if not k or not v:
                raise errors.invalid("Im Aussprache-Wörterbuch braucht jeder Eintrag ein Wort und eine Aussprache. Bitte fülle beide Felder oder entferne den Eintrag.")
            if k.lower() in {c.lower() for c in clean}:
                raise errors.invalid(f"Das Wort „{k}“ steht mehrfach im Aussprache-Wörterbuch. Bitte entferne einen der Einträge.")
            clean[k] = v
        with self._lock:
            self.data["pronunciation"] = clean; self._save()
        return clean

    def set_speech(self, lebendigkeit: float, ausdruck: float) -> dict:
        """Klang der Sprachsynthese in Weg B (Regler 0 bis 1, Vorgabe 0,5)."""
        with self._lock:
            self.data["speech"] = {"lebendigkeit": round(lebendigkeit, 3), "ausdruck": round(ausdruck, 3)}; self._save()
        return dict(self.data["speech"])

    def set_favorites(self, ids: list) -> list[str]:
        """Merkliste der Lieblingsstimmen. Unbekannte Kennungen schaden nicht; die Liste nennt nur Stimmen, keine Inhalte."""
        if len(ids) > MAX_FAVORITES:
            raise errors.invalid(f"Es lassen sich höchstens {MAX_FAVORITES} Stimmen als Favorit markieren.")
        from .voices import ID
        if not all(isinstance(i, str) and ID.fullmatch(i) for i in ids):
            raise errors.invalid("Die Favoritenliste enthält eine ungültige Stimmkennung.")
        clean = _ids(ids)
        with self._lock:
            self.data["favorite_voices"] = clean; self._save()
        return clean
