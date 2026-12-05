"""Fehler mit festen Kennungen und deutschen Meldungen für Tonleute.

Jede Meldung sagt, was passiert ist, ob die Session verändert wurde und was als Nächstes zu tun ist. Anrede: du.
"""


class TiongError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, session_changed: bool = False):
        super().__init__(message)
        self.code, self.message, self.status, self.session_changed = code, message, status, session_changed

    def public(self) -> dict:
        return {"code": self.code, "severity": "fehler", "message": self.message, "session_changed": self.session_changed}


def pt_unreachable(): return TiongError("pt_nicht_erreichbar", "Pro Tools ist nicht erreichbar. Bitte starte Pro Tools und öffne eine Session.", 503)
def pt_timeout(): return TiongError("pt_antwortet_nicht", "Pro Tools antwortet nicht. Bitte prüfe, ob in Pro Tools ein Dialogfenster offen ist, und versuche es dann erneut.", 504)
def no_session(): return TiongError("keine_session", "In Pro Tools ist keine Session geöffnet. Bitte öffne die Session mit dem O-Ton.", 409)
def no_selection(): return TiongError("keine_selektion", "Es ist kein Bereich markiert. Bitte markiere den O-Ton in Pro Tools.", 409)
def no_track(): return TiongError("keine_spur", "In Pro Tools ist kein O-Ton markiert. Bitte markiere den O-Ton auf seiner Spur, zum Beispiel durch Klick auf den Clip.", 409)
def not_audio(name): return TiongError("keine_audiospur", f"„{name}“ ist keine Mono- oder Stereo-Audiospur. Bitte markiere den O-Ton auf einer Audiospur.", 409)
def busy(): return TiongError("job_laeuft", "Es läuft bereits eine Verarbeitung. Tiong bearbeitet immer nur einen O-Ton zur Zeit. Bitte warte, bis sie fertig ist, oder brich sie ab.", 409)
def model_missing(what): return TiongError("modell_fehlt", f"Ein Modell fehlt: {what}. Bitte installiere Tiong neu oder wende dich an die Technik.", 503)
def cancelled(): return TiongError("abgebrochen", "Die Verarbeitung wurde abgebrochen. Die Session wurde nicht verändert.", 409)
def invalid(msg): return TiongError("eingabe_ungueltig", msg, 400)
