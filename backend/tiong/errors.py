"""Fehler mit festen Kennungen und Meldungen für Tonleute (Deutsch oder Englisch, siehe i18n).

Jede Meldung sagt, was passiert ist, ob die Session verändert wurde und was als Nächstes zu tun ist. Anrede: du.
"""
from .i18n import T


class TiongError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, session_changed: bool = False):
        super().__init__(message)
        self.code, self.message, self.status, self.session_changed = code, message, status, session_changed

    def public(self) -> dict:
        return {"code": self.code, "severity": "fehler", "message": self.message, "session_changed": self.session_changed}


def pt_unreachable(): return TiongError("pt_nicht_erreichbar", T("Pro Tools ist nicht erreichbar. Bitte starte Pro Tools und öffne eine Session.",
    "Pro Tools cannot be reached. Please start Pro Tools and open a session."), 503)
def pt_timeout(): return TiongError("pt_antwortet_nicht", T("Pro Tools antwortet nicht. Bitte prüfe, ob in Pro Tools ein Dialogfenster offen ist, und versuche es dann erneut.",
    "Pro Tools is not responding. Please check whether a dialog is open in Pro Tools, then try again."), 504)
def no_session(): return TiongError("keine_session", T("In Pro Tools ist keine Session geöffnet. Bitte öffne die Session mit dem O-Ton.",
    "No session is open in Pro Tools. Please open the session with the recording."), 409)
def no_selection(): return TiongError("keine_selektion", T("Es ist kein Bereich markiert. Bitte markiere den O-Ton in Pro Tools.",
    "Nothing is selected. Please select the recording in Pro Tools."), 409)
def no_track(): return TiongError("keine_spur", T("In Pro Tools ist kein O-Ton markiert. Bitte markiere den O-Ton auf seiner Spur, zum Beispiel durch Klick auf den Clip.",
    "No recording is selected in Pro Tools. Please select the recording on its track, for example by clicking the clip."), 409)
def not_audio(name): return TiongError("keine_audiospur", T(f"„{name}“ ist keine Mono- oder Stereo-Audiospur. Bitte markiere den O-Ton auf einer Audiospur.",
    f"“{name}” is not a mono or stereo audio track. Please select the recording on an audio track."), 409)
def busy(): return TiongError("job_laeuft", T("Es läuft bereits eine Verarbeitung. Tiong bearbeitet immer nur einen O-Ton zur Zeit. Bitte warte, bis sie fertig ist, oder brich sie ab.",
    "A job is already running. Tiong processes one recording at a time. Please wait until it has finished, or cancel it."), 409)
def model_missing(what): return TiongError("modell_fehlt", T(f"Ein Modell fehlt: {what}. Bitte installiere Tiong neu oder wende dich an die Technik.",
    f"A model is missing: {what}. Please reinstall Tiong or contact your technical support."), 503)
def cancelled(): return TiongError("abgebrochen", T("Die Verarbeitung wurde abgebrochen. Die Session wurde nicht verändert.",
    "The job was canceled. The session was not changed."), 409)
def invalid(msg): return TiongError("eingabe_ungueltig", msg, 400)
