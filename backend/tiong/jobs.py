"""Job-Ablauf: genau ein Job zur Zeit, Fortschritt als Ereignisse, sauberer Abbruch, Aufräumen.

Datenschutz: Das Original verlässt das Pro-Tools-Projekt nicht. Der Zwischenordner für den Export liegt im
Session-Ordner selbst (SESSION_TEMP); die Export-Datei wird sofort nach dem Einlesen gelöscht, danach existieren
Quelle und Transkript ausschließlich im Arbeitsspeicher. Nur wenn der Session-Ordner nicht beschreibbar ist,
weicht Tiong auf den eigenen Temp-Ordner aus und meldet das. Die Session wird
erst im letzten Schritt („einsetzen“) verändert; bis dahin lässt ein Abbruch sie unberührt.
"""
from __future__ import annotations
import logging, os, re, shutil, threading, time, uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional
import numpy as np
from scipy.signal import stft
from . import audio, editor, errors, extract, i18n, timing, wavio
from .engines import Voice
from .i18n import T
from .textnorm_de import normalisiere
from .textnorm_en import normalize as normalize_en

log = logging.getLogger("tiong.jobs")
DENOISE_SR = 48000                    # Rate der Rauschminderung (DeepFilterNet3)
STEPS = {"a": ("export", "umwandlung", "einsetzen"), "b": ("export", "erkennung", "freigabe", "synthese", "einsetzen"),
         "f": ("export", "trennung", "sprecherwahl", "umwandlung", "mischung", "einsetzen"), "r": ("export", "referenz"),
         "e": ("export", "analyse", "bearbeitung", "einsetzen")}
ACTIVE = ("export", "umwandlung", "erkennung", "freigabe", "synthese", "trennung", "sprecherwahl", "mischung", "referenz", "analyse", "bearbeitung", "wartet", "einsetzen")
MODES = ("a", "b", "f", "r", "e")     # a, b: verfremden; f: Stimme freistellen; r: Referenz für das Freistellen merken; e: Editor
STATE_TEXT = {"export": ("Bereich wird aus Pro Tools geholt", "Getting the selection from Pro Tools"),
              "umwandlung": ("Stimme wird umgewandelt", "Converting the voice"), "erkennung": ("Sprache wird erkannt", "Recognizing speech"),
              "freigabe": ("Transkript wartet auf Freigabe", "Transcript is waiting for approval"),
              "synthese": ("Text wird neu gesprochen", "Re-speaking the text"), "einsetzen": ("Ergebnis wird eingesetzt", "Inserting the result"),
              "wartet": ("Wartet: Bitte stoppe die Wiedergabe in Pro Tools, dann setzt Tiong das Ergebnis ein",
                         "Waiting: please stop playback in Pro Tools, then Tiong will insert the result"),
              "trennung": ("Stimmen werden getrennt", "Separating the voices"),
              "sprecherwahl": ("Wartet auf die Auswahl der Stimme", "Waiting for you to choose the voice"),
              "mischung": ("Neue Mischung wird berechnet", "Computing the new mix"),
              "referenz": ("Stimme wird als Referenz gemerkt", "Remembering the voice as reference"),
              "analyse": ("Ebenen werden berechnet: Geräusch und Stimmen", "Computing the layers: noise and voices"),
              "bearbeitung": ("Bearbeitung im Editor", "Editing in the editor"),
              "fertig": ("Fertig", "Done"), "fehler": ("Fehler", "Error"), "abgebrochen": ("Abgebrochen", "Canceled")}
_PROTECTION = {
    "a": {"schuetzt": [("Klangfarbe der Stimme", "Timbre of the voice")],
          "schuetzt_nicht": [("Wortwahl", "Choice of words"), ("Dialekt und Akzent", "Dialect and accent"),
                             ("Sprechmelodie und Tempo", "Intonation and pace"), ("Pausen und Atmer", "Pauses and breaths")]},
    "b": {"schuetzt": [("Klangfarbe der Stimme", "Timbre of the voice"), ("Sprechmelodie und Tempo", "Intonation and pace"),
                       ("Pausen und Atmer", "Pauses and breaths"), ("Dialekt und Akzent in der Aussprache", "Dialect and accent in pronunciation")],
          "schuetzt_nicht": [("Wortwahl und Inhalt, soweit sie im Transkript nicht geändert werden",
                              "Choice of words and content, unless changed in the transcript")]},
    # Freistellen verfremdet nichts – das muss überall stehen, wo sonst der Schutz steht.
    "f": {"schuetzt": [], "schuetzt_nicht": [("Nichts: Freistellen verfremdet nicht, die Stimme bleibt erkennbar",
                                              "Nothing: isolating does not disguise, the voice stays recognizable")]},
    "r": {"schuetzt": [], "schuetzt_nicht": []},
    "e": {"schuetzt": [], "schuetzt_nicht": [("Nichts: Der Editor verfremdet nicht, die Stimme bleibt erkennbar",
                                              "Nothing: the editor does not disguise, the voice stays recognizable")]},
}
SPEECH_LANGUAGES = ("de", "en")        # Sprache des O-Tons (Weg B): Erkennung, Sprachkennzeichen der Synthese, Zahlenregel


def protection(mode: str) -> dict:
    """Was ein Weg schützt und was nicht, in der Sprache der Oberfläche."""
    return {k: [T(*t) for t in v] for k, v in _PROTECTION[mode].items()}


def state_text(state: str) -> str:
    return T(*STATE_TEXT[state])


def normalize_text(text: str, language: str, pron: dict) -> str:
    """Zahlen, Daten und Abkürzungen ausschreiben – nach den Regeln der Sprache des O-Tons."""
    return normalize_en(text, pronunciation=pron) if language == "en" else normalisiere(text, aussprache=pron)
SESSION_TEMP = ".tiong-temp"          # Zwischenordner im Session-Ordner, wird nach jedem Auftrag entfernt
MAX_SEGMENT_CHARS = 5000
SHUTDOWN_WAIT_S = 90                  # so lange wartet das Dienstende höchstens auf ein laufendes Einsetzen
TIMINGS = ("cliplaenge", "natuerlich")    # Weg B: so lang wie die markierte Stelle oder natürliche Sprechlänge
PLAYBACK_WAIT_S = 30 * 60             # so lange wartet ein fertiges Ergebnis darauf, dass die Wiedergabe in Pro Tools stoppt
VERIFY_PAD = 64                       # so viele Samples vor und nach dem Ergebnis werden beim Nachmessen mitgelesen
MIN_LEVEL_RATIO = 0.03                # Ergebnis leiser als −30 dB unter der Quelle gilt als unbrauchbar


@dataclass
class Job:
    id: str
    mode: str
    voice: Optional[Voice]              # Ersatzstimme; beim Freistellen nur, wenn die freigestellte Person zusätzlich verfremdet wird
    placement: str
    language: str = "de"                # Sprache des O-Tons
    extract: dict = field(default_factory=dict)                     # Freistellen: output, gain_db, speaker
    speakers: Optional[list] = field(default=None, repr=False)      # erkannte Sprecher mit Hörprobe, nur im Speicher
    chosen: Optional[int] = None
    choice_deadline: float = 0.0
    _chosen: threading.Event = field(default_factory=threading.Event, repr=False)
    state: str = "export"
    progress: float = 0.0
    warnings: list = field(default_factory=list)
    error: Optional[dict] = None
    context: Optional[dict] = None
    result: Optional[dict] = None
    created: float = field(default_factory=time.time)
    timings: dict = field(default_factory=dict)
    segments: Optional[list] = field(default=None, repr=False)      # nur im Speicher
    events: list = field(default_factory=list, repr=False)
    finished: bool = False
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    _approved: threading.Event = field(default_factory=threading.Event, repr=False)
    _cond: threading.Condition = field(default_factory=threading.Condition, repr=False)
    _last_emit: tuple = field(default=(0.0, -1.0, ""), repr=False)
    approve_opts: dict = field(default_factory=dict, repr=False)
    approval_deadline: float = 0.0      # Uhrzeit, zu der ein nicht freigegebenes Transkript verworfen wird
    approved_text: Optional[list] = field(default=None, repr=False)   # Wortlaut im Augenblick der Freigabe, nur im Speicher
    edit: Optional[editor.Edit] = field(default=None, repr=False)     # Editor: Bearbeitung, nur im Arbeitsspeicher
    edit_deadline: float = 0.0
    handles: tuple = (0, 0)                                          # Überhang vor/hinter der Markierung (Samples)

    @property
    def active(self) -> bool: return self.state in ACTIVE

    @property
    def steps(self) -> tuple:
        """Die Schritte dieses Auftrags. Beim Freistellen entfallen die Auswahl (mit Referenz) und die Umwandlung (ohne Ersatzstimme)."""
        skip = set()
        if self.mode == "f":
            if self.extract.get("speaker") in ("referenz", "alle"): skip.add("sprecherwahl")
            if self.voice is None: skip.add("umwandlung")
        return tuple(st for st in STEPS[self.mode] if st not in skip)

    def _where(self) -> dict:
        steps, state = self.steps, self.state                  # einmal lesen: der Zustand kann sich währenddessen ändern
        at = "einsetzen" if state == "wartet" else state           # Warten gehört zum Schritt „Einsetzen“
        return {"state": state, "state_text": state_text(state), "progress": round(self.progress, 3),
                "step": steps.index(at) + 1 if at in steps else None, "steps": len(steps),
                "elapsed_s": round(time.time() - self.created, 1)}

    def summary(self) -> str:
        """Ein Satz zum Vorlesen (Screenreader, Sprachbedienung)."""
        w = self._where()
        if self.state == "fertig" and self.mode == "r":
            return T("Fertig. Die Stimme ist als Referenz gemerkt. Markiere jetzt die Stelle, an der du sie freistellen willst.",
                     "Done. The voice is remembered as reference. Now select the section where you want to isolate it.")
        if self.state == "fertig" and self.result and self.result.get("tracks"):
            names, n = self.result["tracks"], len(self.warnings)
            lst = ", ".join(f"„{x}“" for x in names) if i18n.language() != "en" else ", ".join(f"“{x}”" for x in names)
            return T(f"Fertig. {len(names)} Stimmen liegen einzeln auf neuen Spuren unter dem O-Ton: {lst}." + (f" Es gibt {n} Hinweis{'e' if n != 1 else ''}." if n else ""),
                     f"Done. {len(names)} voices are on separate new tracks below the recording: {lst}." + (f" There {'is 1 note' if n == 1 else f'are {n} notes'}." if n else ""))
        if self.state == "fertig" and self.result:
            t, n = self.result["track"], len(self.warnings)
            if i18n.language() == "en":
                where = f"on the new track “{t}”" if self.result["placement"] == "new_track" else f"on the track “{t}”"
                extra = f" There {'is 1 note' if n == 1 else f'are {n} notes'}." if n else ""
                return f"Done. The result is {where}.{extra}"
            ort = f"auf der neuen Spur „{t}“" if self.result["placement"] == "new_track" else f"auf der Spur „{t}“"
            extra = f" Es gibt {n} Hinweis{'e' if n != 1 else ''}." if n else ""
            return f"Fertig. Das Ergebnis liegt {ort}.{extra}"
        if self.state == "fehler" and self.error:
            return T("Fehler. ", "Error. ") + self.error["message"]
        if self.state == "abgebrochen":
            return T("Abgebrochen. Die Session wurde nicht verändert.", "Canceled. The session was not changed.")
        return T(f"Schritt {w['step']} von {w['steps']}: {w['state_text']}, {round(self.progress * 100)} Prozent.",
                 f"Step {w['step']} of {w['steps']}: {w['state_text']}, {round(self.progress * 100)} percent.")

    def public(self) -> dict:
        choosing = self.state == "sprecherwahl" and self.speakers is not None
        return {"id": self.id, "mode": self.mode, "voice": self.voice.public() if self.voice else None, "placement": self.placement,
                "language": self.language, **self._where(), "extract": dict(self.extract) or None, "needs_speaker": choosing,
                "speakers": [sp.public(self.id) for sp in self.speakers] if choosing else None,
                "choice_remaining_s": max(0, round(self.choice_deadline - time.time())) if choosing else None,
                "summary": self.summary(), "active": self.active, "warnings": list(self.warnings),
                "error": self.error, "context": self.context, "result": self.result, "protection": protection(self.mode),
                "can_cancel": self.state in ACTIVE and self.state != "einsetzen", "needs_approval": self.state == "freigabe",
                "approval_remaining_s": max(0, round(self.approval_deadline - time.time())) if self.state == "freigabe" else None,
                "timings": {k: round(v, 2) for k, v in self.timings.items()}}

    def warn(self, code: str, text: str):
        self.warnings.append({"code": code, "severity": "warnung", "text": text})

    def emit(self, force: bool = True, **extra):
        """Ereignis für den Strom. Reiner Fortschritt wird gedrosselt: höchstens je Prozentpunkt oder einmal pro Sekunde."""
        with self._cond:
            t, p, st = self._last_emit
            now = time.time()
            if not force and st == self.state and self.progress - p < 0.01 and now - t < 1.0:
                return
            self._last_emit = (now, self.progress, self.state)
            self.events.append({"seq": len(self.events), **self._where(), "announce": force, **extra})
            self._cond.notify_all()

    def wait_events(self, after: int, timeout: float) -> list:
        with self._cond:
            if len(self.events) <= after and not self.finished:
                self._cond.wait(timeout)
            return self.events[after:]


class JobManager:
    def __init__(self, cfg, protools, converter, recognizer, synthesizer, settings):
        self.cfg, self.pt, self.vc, self.asr, self.tts, self.settings = cfg, protools, converter, recognizer, synthesizer, settings
        self._lock = threading.Lock()
        self.current: Optional[Job] = None
        self._thread: Optional[threading.Thread] = None
        self._session_temp: Optional[Path] = None
        self.reference: Optional[dict] = None                      # gemerkte Zielstimme fürs Freistellen: Stimmabdruck, nur im Speicher
        self.purge_temp()

    def purge_temp(self):
        """Beim Start und beim Beenden: alles entfernen, was ein Lauf hinterlassen haben könnte – auch im Session-Ordner.

        Welcher Session-Ordner zuletzt benutzt wurde, steht in einer Merkdatei; so findet auch der nächste Start den Rest
        eines Laufs, der hart beendet wurde (Absturz, Stromausfall).
        """
        shutil.rmtree(self.cfg.temp_dir, ignore_errors=True)
        note = self.cfg.support_dir / "session-temp"
        try:
            last = Path(note.read_text(encoding="utf-8").strip())
            if last.name == SESSION_TEMP and last.is_absolute():       # nie etwas anderes löschen als den eigenen Zwischenordner
                shutil.rmtree(last, ignore_errors=True)
            else:
                last = None
        except (OSError, ValueError):
            last = None
        if self._session_temp is not None:
            shutil.rmtree(self._session_temp, ignore_errors=True)
        if not any(p is not None and p.exists() for p in (last, self._session_temp)):     # sonst beim nächsten Start noch einmal versuchen
            self._note(None)

    def _note(self, text: Optional[str]):
        """Merkdatei für den Zwischenordner der Session: nur während eines Auftrags, nur für den Benutzer lesbar."""
        note = self.cfg.support_dir / "session-temp"
        try:
            if text is None:
                note.unlink(missing_ok=True)
            else:
                with os.fdopen(os.open(note, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                    f.write(text)
        except OSError:
            pass

    def _job_dir(self, job: "Job", ctx) -> Path:
        """Zwischenordner im Session-Ordner, damit das Original das Projekt nicht verlässt. Reste früherer Läufe fliegen raus."""
        root = Path(ctx.session_dir) / SESSION_TEMP
        try:
            if root.is_symlink() or root.is_file():                # ein Verweis würde den Export aus dem Projekt lenken
                root.unlink()
            shutil.rmtree(root, ignore_errors=True)
            os.makedirs(ctx.session_dir, exist_ok=True)
            os.mkdir(root, 0o700)
            os.mkdir(root / job.id, 0o700)
            if os.path.realpath(root) != os.path.join(os.path.realpath(ctx.session_dir), SESSION_TEMP):
                raise OSError("Zwischenordner liegt nicht im Session-Ordner")
            self._session_temp = root
            self._note(str(root))
            return root / job.id
        except OSError:
            job.warn("zwischenordner_ausserhalb", T("Der Session-Ordner ist nicht beschreibbar. Für den Export hat Tiong kurz einen eigenen "
                     "Zwischenordner außerhalb des Projekts benutzt; die Datei wurde sofort wieder gelöscht.",
                     "The session folder is not writable. For the export, Tiong briefly used its own temporary folder outside "
                     "the project; the file was deleted immediately."))
            tmp = self.cfg.temp_dir / job.id
            tmp.mkdir(parents=True, exist_ok=True, mode=0o700)
            return tmp

    def shutdown(self):
        """Beim Beenden des Dienstes: laufenden Job abbrechen, Transkript verwerfen, Temp-Ordner leeren."""
        j = self.current
        if j:
            with j._cond:                                          # Marke setzen und Zustand lesen in einem Zug (wie _step)
                j._cancel.set()
                j._approved.set()
                j._chosen.set()
                j.segments = j.approved_text = j.speakers = None
                inserting = j.state == "einsetzen"
            if inserting and self._thread is not None:
                # Mitten im Einsetzen wird nichts abgerissen: Eine halb angelegte Spur oder eine unter Pro Tools gelöschte Datei
                # wäre schlimmer als ein paar Sekunden Wartezeit. Das Nachmessen danach bricht bei gesetzter Abbruch-Marke ab.
                log.info("Dienstende während des Einsetzens: warte auf Pro Tools")
                self._thread.join(SHUTDOWN_WAIT_S)
        self.reference = None
        self.purge_temp()

    # --- Steuerung --------------------------------------------------------------------
    def start(self, mode: str, voice: Optional[Voice], placement: str, language: str = "de", extract_opts: Optional[dict] = None) -> Job:
        if mode not in MODES or placement not in ("new_track", "replace") or language not in SPEECH_LANGUAGES:
            raise errors.invalid(T("Unbekannter Weg, unbekannte Platzierung oder unbekannte Sprache.", "Unknown method, placement or language."))
        if mode in ("a", "b") and voice is None:
            raise errors.invalid(T("Bitte wähle eine Ersatzstimme.", "Please choose a replacement voice."))
        opts = {}
        if mode == "f":
            o = extract_opts or {}
            opts = {"output": o.get("output", "vordergrund"), "gain_db": float(o.get("gain_db", extract.GAIN_DEFAULT)), "speaker": o.get("speaker", "auto")}
            if opts["output"] not in extract.OUTPUTS or opts["speaker"] not in ("auto", "referenz", "alle") or not extract.GAIN_MIN <= opts["gain_db"] <= extract.GAIN_MAX:
                raise errors.invalid(T(f"Unbekannte Einstellung fürs Freistellen. Der Abstand liegt zwischen {extract.GAIN_MIN:.0f} und {extract.GAIN_MAX:.0f} Dezibel.",
                                       f"Unknown setting for isolating. The distance is between {extract.GAIN_MIN:.0f} and {extract.GAIN_MAX:.0f} decibels."))
            if opts["speaker"] == "alle":                           # jede Stimme für sich auf eine eigene Spur, immer neue Spuren
                if voice is not None:
                    raise errors.invalid(T("„Alle Stimmen auf eigene Spuren“ lässt sich nicht mit dem Verfremden verbinden.",
                                           "“All voices on separate tracks” cannot be combined with disguising."))
                placement = "new_track"
            if opts["speaker"] == "referenz" and self.reference_public()["present"] is False:
                raise errors.TiongError("keine_referenz", T("Es ist keine Referenzstimme gemerkt. Markiere in Pro Tools eine Stelle, an der nur die "
                                      "gewünschte Person spricht, und wähle „Als Referenz merken“. Oder lass Tiong die Stimmen selbst erkennen.",
                                      "No reference voice is remembered. Select a section in Pro Tools where only the wanted person speaks and "
                                      "choose “Remember as reference”. Or let Tiong detect the voices itself."), 409)
        if mode == "e" and not (getattr(self.vc, "analyze", None) and getattr(self.vc, "denoise", None)):
            raise errors.TiongError("editor_fehlt", T("Der Editor ist in dieser Installation nicht vorhanden.",
                                                      "The editor is not available in this installation."), 501)
        if mode == "e":
            voice = None
        if mode in ("f", "r") and not getattr(self.vc, "analyze", None):
            raise errors.TiongError("freistellen_fehlt", T("Das Freistellen ist in dieser Installation nicht vorhanden.",
                                                           "Isolating is not available in this installation."), 501)
        if mode == "r":
            voice = None
        with self._lock:
            if self.current and self.current.active:
                raise errors.busy()
            job = Job(id=uuid.uuid4().hex[:12], mode=mode, voice=voice, placement=placement, language=language, extract=opts)
            self.current = job
            self._thread = threading.Thread(target=self._run, args=(job,), name="tiong-job", daemon=True)
            self._thread.start()
            return job

    def get(self, job_id: str) -> Job:
        j = self.current
        if not j or j.id != job_id:
            raise errors.TiongError("job_unbekannt", T("Diesen Auftrag gibt es nicht (mehr). Bitte starte einen neuen.",
                                                       "This job does not exist (any more). Please start a new one."), 404)
        return j

    def cancel(self, job_id: str) -> Job:
        j = self.get(job_id)
        with j._cond:                                              # Prüfung und Abbruch-Marke in einem Zug – siehe _step()
            if not j.active:
                raise errors.TiongError("nicht_aktiv", T("Dieser Auftrag läuft nicht mehr. Es gibt nichts abzubrechen.",
                                                          "This job is no longer running. There is nothing to cancel."), 409)
            if j.state == "einsetzen":
                raise errors.TiongError("nicht_abbrechbar", T("Das Ergebnis wird gerade eingesetzt. Dieser Schritt lässt sich nicht abbrechen. "
                                      "Du kannst ihn danach in Pro Tools rückgängig machen.",
                                      "The result is being inserted. This step cannot be canceled. You can undo it in Pro Tools afterwards."), 409)
            j._cancel.set(); j._approved.set(); j._chosen.set()
        return j

    # --- Freistellen: Referenz und Sprecherwahl ---------------------------------------
    def reference_public(self) -> dict:
        """Ob eine Zielstimme gemerkt ist. Der Stimmabdruck selbst verlässt den Dienst nie."""
        r = self.reference
        if r and time.time() - r["created"] > self.cfg.reference_timeout_s:
            r = self.reference = None                              # ein Stimmabdruck bleibt nicht länger liegen als nötig
        if not r:
            return {"present": False, "seconds": None, "remaining_s": None}
        return {"present": True, "seconds": round(r["seconds"], 1), "remaining_s": max(0, round(self.cfg.reference_timeout_s - (time.time() - r["created"])))}

    def clear_reference(self) -> dict:
        self.reference = None
        return self.reference_public()

    def _choosing(self, job_id: str) -> Job:
        j = self.get(job_id)
        if j.state != "sprecherwahl" or j.speakers is None or j._chosen.is_set():
            raise errors.TiongError("keine_sprecherwahl", T("Dieser Auftrag wartet gerade nicht auf die Auswahl einer Stimme.",
                                                            "This job is not waiting for you to choose a voice right now."), 409)
        return j

    def speaker_list(self, job_id: str) -> list[dict]:
        j = self._choosing(job_id)
        return [sp.public(j.id) for sp in j.speakers]

    def speaker_preview(self, job_id: str, index: int) -> bytes:
        j = self._choosing(job_id)
        if not 0 <= index < len(j.speakers):
            raise errors.TiongError("sprecher_unbekannt", T("Diese Stimme gibt es in der Auswahl nicht.", "This voice is not in the list."), 404)
        return wavio.encode(j.speakers[index].preview, extract.SR, "PCM_16")

    def choose_speaker(self, job_id: str, index: int) -> Job:
        j = self._choosing(job_id)
        with j._cond:
            if j.state != "sprecherwahl" or j._chosen.is_set() or j.speakers is None:
                raise errors.TiongError("keine_sprecherwahl", T("Dieser Auftrag wartet gerade nicht auf die Auswahl einer Stimme.",
                                                                "This job is not waiting for you to choose a voice right now."), 409)
            if not 0 <= index < len(j.speakers):
                raise errors.TiongError("sprecher_unbekannt", T("Diese Stimme gibt es in der Auswahl nicht.", "This voice is not in the list."), 404)
            j.chosen = index
            j._chosen.set()
        return j

    def _editable(self, job_id: str) -> Job:
        j = self.get(job_id)
        if j.state != "freigabe" or j.segments is None or j._approved.is_set():     # nach der Freigabe ändert niemand mehr den Text
            raise errors.TiongError("kein_transkript", T("Für diesen Auftrag liegt gerade kein Transkript vor. Ein Transkript gibt es nur "
                                  "in Weg B, solange der Auftrag auf die Freigabe wartet.",
                                  "There is no transcript for this job right now. A transcript only exists in Method B while the job is "
                                  "waiting for approval."), 409)
        return j

    def transcript(self, job_id: str) -> list[dict]:
        j = self._editable(job_id)
        off = j.context["sel_in"] / j.context["sample_rate"]
        return [{"index": i, "start": s.start, "end": s.end, "session_start_s": round(off + s.start, 3), "text": s.text}
                for i, s in enumerate(j.segments)]

    def set_transcript(self, job_id: str, texts: list[str]) -> Job:
        j = self._editable(job_id)
        if len(texts) != len(j.segments):
            raise errors.invalid(T(f"Das Transkript hat {len(j.segments)} Abschnitte, geschickt wurden {len(texts)}. Bitte schicke für jeden Abschnitt einen Text.",
                                   f"The transcript has {len(j.segments)} sections, but {len(texts)} were sent. Please send one text per section."))
        if any(len(str(t)) > MAX_SEGMENT_CHARS for t in texts):
            raise errors.invalid(T(f"Ein Abschnitt ist zu lang. Erlaubt sind höchstens {MAX_SEGMENT_CHARS} Zeichen je Abschnitt.",
                                   f"A section is too long. At most {MAX_SEGMENT_CHARS} characters per section are allowed."))
        for seg, t in zip(j.segments, texts):
            seg.text = str(t)
        j.approval_deadline = time.time() + self.cfg.approval_timeout_s      # wer am Text arbeitet, verliert ihn nicht an die Frist
        return j

    def approve(self, job_id: str, timing_mode: str = "cliplaenge") -> Job:
        j = self.get(job_id)
        if j.state != "freigabe":
            raise errors.TiongError("keine_freigabe_noetig", T("Dieser Auftrag wartet nicht auf eine Freigabe.", "This job is not waiting for approval."), 409)
        if timing_mode not in TIMINGS:
            raise errors.invalid(T("Unbekannte Länge. Möglich sind „cliplaenge“ (so lang wie die markierte Stelle) und „natuerlich“ (natürliche Sprechlänge).",
                               "Unknown length. Possible values are “cliplaenge” (as long as the selection) and “natuerlich” (natural speaking length)."))
        with j._cond:                                              # Prüfen, Text einfrieren und freigeben sind unteilbar
            if j.state != "freigabe" or j._approved.is_set():
                raise errors.TiongError("keine_freigabe_noetig", T("Dieser Auftrag wartet nicht auf eine Freigabe.", "This job is not waiting for approval."), 409)
            texts = [" ".join(s.text.split()) for s in j.segments or []]      # Tabulatoren und Zeilenumbrüche werden Leerzeichen
            if not any(texts):
                raise errors.TiongError("transkript_leer", T("Das Transkript ist leer. Bitte trage den Text ein, der gesprochen werden soll, oder brich den Auftrag ab.",
                                                                    "The transcript is empty. Please enter the text to be spoken, or cancel the job."), 409)
            j.approved_text = [t for t in texts if t]
            # Für das satzweise Einsetzen: Text je Abschnitt mit seiner Stelle im Original (leere Abschnitte bleiben still).
            j.approve_opts = {"slots": [(seg.start, seg.end, t) for seg, t in zip(j.segments, texts)], "timing": timing_mode}
            j._approved.set()
        return j

    def wait(self, timeout: float = 60):
        if self._thread: self._thread.join(timeout)

    # --- Ablauf -----------------------------------------------------------------------
    def _step(self, job: Job, state: str, progress: float):
        with job._cond:                                            # Abbruchprüfung und Zustandswechsel sind unteilbar
            if job._cancel.is_set():
                raise errors.cancelled()
            job.state, job.progress = state, progress
        log.debug("Job %s: %s (%.0f %%)", job.id, state, progress * 100)
        job.emit()

    def _wait_for_stop(self, job: Job):
        """Wartet, bis der Transport in Pro Tools steht. Abbrechbar; nach PLAYBACK_WAIT_S gibt Tiong auf."""
        deadline, shown = time.monotonic() + PLAYBACK_WAIT_S, False
        while not self.pt.transport_stopped():
            if not shown:
                self._step(job, "wartet", 0.96); shown = True
            if time.monotonic() > deadline:
                raise errors.TiongError("wiedergabe_laeuft", T(f"In Pro Tools lief die Wiedergabe länger als {PLAYBACK_WAIT_S // 60} Minuten. "
                                      "Das Ergebnis wurde verworfen, die Session wurde nicht verändert. Bitte starte den Auftrag erneut.",
                                      f"Playback in Pro Tools ran for more than {PLAYBACK_WAIT_S // 60} minutes. The result was discarded, "
                                      "the session was not changed. Please start the job again."), 409)
            if job._cancel.wait(1.0):
                raise errors.cancelled()

    def _progress(self, job: Job, lo: float, span: float):
        def prog(p):
            job.progress = lo + span * p; job.emit(force=False)
        return prog

    def _guard_reference(self, job: Job, engine, mono: np.ndarray, sr: int):
        """Das Original darf nie Referenzstimme sein – in beiden Wegen. Vergleich über den Stimmabdruck, nicht über Samples."""
        measure = getattr(engine, "speaker_similarity", None)
        sim = measure(audio.resample(mono, sr, engine.sample_rate), job.voice, job._cancel.is_set) if measure else None
        if sim is None or sim < -0.5:                              # kein Messverfahren oder zu kurz für einen Stimmabdruck
            job.warn("stimmvergleich_nicht_moeglich", T("Tiong konnte nicht prüfen, ob die Ersatzstimme der Stimme im O-Ton gleicht "
                     "(die Stelle ist dafür zu kurz). Bitte achte selbst darauf, dass die Ersatzstimme nicht von der Quelle stammt.",
                     "Tiong could not check whether the replacement voice resembles the voice in the recording (the selection is too short "
                     "for that). Please make sure yourself that the replacement voice does not come from the source."))
            return
        if sim >= self.cfg.same_speaker_threshold:
            log.warning("Job %s: Referenzstimme gleicht der Quelle (%.2f)", job.id, sim)
            raise errors.TiongError("original_als_referenz", T("Die gewählte Ersatzstimme klingt wie die Stimme im O-Ton. Zum Schutz der Quelle "
                                  "verarbeitet Tiong das nicht. Bitte wähle eine andere Stimme. Ist die Stelle schon mit dieser Stimme verfremdet, "
                                  "mache zuerst das Einsetzen in Pro Tools rückgängig. Die Session wurde nicht verändert.",
                                  "The selected replacement voice sounds like the voice in the recording. To protect the source, Tiong will not "
                                  "process this. Please choose another voice. If this selection has already been processed with this voice, first "
                                  "undo the insertion in Pro Tools. The session was not changed."), 409)

    def _run(self, job: Job):
        tmp: Optional[Path] = None
        t0 = time.perf_counter()
        state, error, result, touching = "fehler", None, None, False
        try:
            self._step(job, "export", 0.02)
            ctx = self.pt.context()
            job.context = ctx.public()
            log.debug("Job %s: Weg %s, %s Samples bei %s Hz, %s Kanäle, %s weitere Spuren in der Region, Ziel %s", job.id, job.mode,
                      ctx.frames, ctx.sample_rate, ctx.channels, len(ctx.others), job.placement)
            if job.mode == "e" and ctx.frames / ctx.sample_rate > self.cfg.editor_max_s:
                raise errors.TiongError("selektion_zu_lang", T(f"Für den Editor ist der markierte Bereich zu lang. Möglich sind bis zu "
                                      f"{int(self.cfg.editor_max_s // 60)} Minuten. Bitte markiere einen kürzeren Abschnitt. Die Session wurde nicht verändert.",
                                      f"The selection is too long for the editor. Up to {int(self.cfg.editor_max_s // 60)} minutes are possible. "
                                      "Please select a shorter section. The session was not changed."), 409)
            if ctx.frames / ctx.sample_rate > self.cfg.max_seconds:
                raise errors.TiongError("selektion_zu_lang", T(f"Der markierte Bereich ist länger als {int(self.cfg.max_seconds // 60)} Minuten. "
                                      "Bitte markiere einen kürzeren Abschnitt. Die Session wurde nicht verändert.",
                                      f"The selection is longer than {int(self.cfg.max_seconds // 60)} minutes. Please select a shorter "
                                      "section. The session was not changed."), 409)
            tmp = self._job_dir(job, ctx)
            # Überhang (Handles): vor und hinter der Markierung mitbearbeiten – nicht beim Merken einer Referenz, dort zählt nur die Markierung
            h = 0 if job.mode == "r" else int(round(float(self.settings.data.get("handle_s", 0.0)) * ctx.sample_rate))
            pre, post = min(h, ctx.sel_in), h
            ctx, src_path = self.pt.resolve_source(ctx, tmp, pre, post)   # bei mehreren Spuren in der Region: die mit Ton
            job.context = ctx.public()
            try:
                src, sr, _ = wavio.read(src_path)
            finally:
                Path(src_path).unlink(missing_ok=True)             # das Original bleibt nur im Arbeitsspeicher
            if sr != ctx.sample_rate or len(src) != ctx.frames + pre + post:
                log.warning("Export: %s statt %s Samples", len(src), ctx.frames + pre + post)
                raise errors.TiongError("export_laenge", T("Pro Tools hat nicht genau den markierten Bereich geliefert. Es wurde nichts "
                                      "eingesetzt, die Session wurde nicht verändert. Bitte versuche es erneut.",
                                      "Pro Tools did not deliver exactly the selection. Nothing was inserted, the session was not changed. "
                                      "Please try again."), 502)
            job.timings["export"] = time.perf_counter() - t0
            mono = audio.to_mono(src)
            wctx = replace(ctx, sel_in=ctx.sel_in - pre, sel_out=ctx.sel_out + post)   # was bearbeitet wird: Markierung samt Überhang
            job.handles = (pre, post)
            if pre or post:
                log.debug("Job %s: Überhang %s / %s Samples", job.id, pre, post)
            if job.mode == "r":                                    # nur die Stimme merken: Die Session wird nicht verändert
                self._remember(job, ctx, mono)
                job.timings["gesamt"] = time.perf_counter() - t0
                result, state = {"reference": self.reference_public()}, "fertig"
                return
            if job.mode not in ("f", "e"):
                del src
            out = (self._way_a(job, wctx, mono) if job.mode == "a" else self._way_b(job, wctx, mono) if job.mode == "b"
                   else self._edit(job, wctx, src, mono) if job.mode == "e" else self._extract(job, wctx, src, mono))
            outs = out if isinstance(out, list) else [(None, out)]      # „alle Stimmen“: mehrere Ergebnisse, jedes auf eine eigene Spur
            del out
            src_rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float64)))) if len(mono) else 0.0
            for _, o in outs:
                out_rms = float(np.sqrt(np.mean(np.square(o, dtype=np.float64)))) if len(o) else 0.0
                quiet = job.mode != "e" and len(outs) == 1 and src_rms > 1e-4 and out_rms < src_rms * MIN_LEVEL_RATIO   # im Editor darf man leise machen
                if not len(o) or not np.isfinite(o).all() or quiet:
                    raise errors.TiongError("ergebnis_unbrauchbar", T("Das Ergebnis ist leer oder fehlerhaft. Es wurde nichts eingesetzt, die Session "
                                          "wurde nicht verändert. Bitte versuche es erneut; bleibt der Fehler, wende dich an die Technik.",
                                          "The result is empty or faulty. Nothing was inserted, the session was not changed. Please try again; "
                                          "if the error persists, contact your technical support."), 500)
            del mono
            inserted, checks, first = [], [], None
            for n, out in outs:
                out, lowered = audio.peak_guard(audio.fade_edges(out, ctx.sample_rate))
                if lowered < -0.05 and not any(w["code"] == "pegelschutz" for w in job.warnings):
                    job.warn("pegelschutz", T(f"Das Ergebnis ist {abs(lowered):.1f}".replace(".", ",") + " Dezibel leiser als das Original, damit es nicht übersteuert. "
                             "Das Original ist dichter ausgesteuert als die neue Stimme. Bitte gleiche den Pegel bei Bedarf am Clip an.",
                             f"The result is {abs(lowered):.1f} decibels quieter than the original so that it does not clip. The original is "
                             "more densely leveled than the new voice. Adjust the clip gain if needed."))
                placement = job.placement if n is None else "new_track"
                if placement == "replace" and len(out) > wctx.frames:
                    placement = "new_track"
                    job.warn("ausweichspur", T("Das Ergebnis ist länger als die markierte Stelle. Damit nichts überschrieben wird, liegt es auf einer neuen Spur.",
                                               "The result is longer than the selection. So that nothing is overwritten, it is on a new track."))
                elif placement == "replace" and len(out) < wctx.frames:  # sonst bliebe hinter dem Ergebnis die Originalstimme stehen
                    fehlt = (wctx.frames - len(out)) / ctx.sample_rate
                    out = audio.fit_length(out, wctx.frames)
                    job.warn("mit_stille_aufgefuellt", T(f"Das Ergebnis ist kürzer als die markierte Stelle. Die letzten {timing.sekunden(fehlt)} "
                             "wurden mit Stille gefüllt, damit vom Original nichts stehen bleibt.",
                             f"The result is shorter than the selection. The last {timing.sekunden(fehlt)} were filled with silence so that "
                             "nothing of the original remains."))
                res_path = tmp / f"{self._clip_name(job, n)}.wav"       # Datei und Clip sagen, was gemacht wurde – nie Spur, Session oder Inhalt
                final = out if out.ndim == 2 and out.shape[1] == ctx.channels else audio.to_channels(out, ctx.channels)   # Freistellen behält das Stereobild
                wavio.write(res_path, final, ctx.sample_rate, ctx.subtype)
                hd = (pre, post) if len(final) > pre + post + ctx.sample_rate // 100 else (0, 0)   # sichtbar ist nur, was zwischen den Überhängen liegt
                visible = final[hd[0]:len(final) - hd[1]]
                suffix = ".tiong" if n is None else ".tiong " + T("Stimme", "Voice") + f" {n}"
                try:
                    while True:
                        # Wer in Pro Tools weiterarbeitet, soll sein Ergebnis nicht verlieren: Läuft die Wiedergabe, wartet Tiong.
                        self._wait_for_stop(job)
                        with job._cond:                                # ab hier nicht mehr abbrechbar; cancel() sieht denselben Stand
                            if job._cancel.is_set():
                                raise errors.cancelled()
                            job.state, job.progress = "einsetzen", 0.97
                        job.emit()
                        touching = True
                        try:
                            ins = self.pt.insert(ctx, res_path, placement, suffix=suffix, after=inserted[-1].track_name if inserted else None,
                                                 handles=hd)
                            break
                        except errors.TiongError as ex:                # Wiedergabe genau zwischen Prüfung und Einsetzen gestartet:
                            if ex.code != "wiedergabe_laeuft":         # insert() hat dann noch nichts verändert – weiter warten
                                raise
                            touching = bool(inserted)
                except errors.TiongError as ex:
                    if not inserted:
                        raise
                    names = ", ".join(f"„{i.track_name}“" for i in inserted)   # ein Teil liegt schon in der Session: das ehrlich sagen
                    raise errors.TiongError("teilweise_eingesetzt", T(f"Nicht alle Stimmen konnten eingesetzt werden. Schon angelegt: {names}. Du kannst "
                                          "diese Spuren löschen oder mit „Rückgängig“ zurücknehmen. Grund: ",
                                          f"Not all voices could be inserted. Already created: {names}. You can delete these tracks or remove "
                                          "them with Undo. Reason: ") + ex.message, ex.status, session_changed=True)
                for code, wtext in ins.warnings:
                    job.warn(code, wtext)
                inserted.append(ins)
                checks.append(self._verify(job, ctx, ins, visible, tmp))
                first = first if first is not None else len(visible)
            ins = inserted[0]
            check = dict(checks[0]) if len(checks) == 1 else {
                "verified": None if any(c["verified"] is None for c in checks) else all(c["verified"] for c in checks),
                "position_offset_samples": max((c["position_offset_samples"] or 0 for c in checks), key=abs)}
            result = {"placement": ins.placement, "track": ins.track_name, "start_sample": ins.start, "frames": first,
                      "selection_frames": ctx.frames, "deviation_samples": first - ctx.frames,
                      "seconds": round(first / ctx.sample_rate, 3), **check,
                      "tracks": [i.track_name for i in inserted] if len(inserted) > 1 else None}
            job.timings["gesamt"] = time.perf_counter() - t0
            log.debug("Job %s fertig: %s, Zeiten %s, Hinweise %s", job.id,      # ohne Spurnamen
                      {k: v for k, v in result.items() if k != "track"}, {k: round(v, 2) for k, v in job.timings.items()}, [w["code"] for w in job.warnings])
            state = "fertig"
        except errors.TiongError as ex:
            if ex.code == "abgebrochen":
                state = "abgebrochen"
            else:
                error = ex.public()
                log.warning("Job %s: %s", job.id, ex.code)
                log.debug("Job %s: Fehler %s", job.id, ex.code, exc_info=True)
        except Exception:
            log.exception("Job %s unerwartet fehlgeschlagen", job.id)
            msg = (T("Unerwarteter Fehler beim Einsetzen. Die Session kann verändert sein: Bitte prüfe in Pro Tools, ob eine Spur mit der Endung "
                     "„.tiong“ oder ein neuer Clip entstanden ist.",
                     "Unexpected error while inserting. The session may have changed: please check in Pro Tools whether a track ending in "
                     "“.tiong” or a new clip was created.") if touching else
                   T("Unerwarteter Fehler. Die Session wurde nicht verändert. Bitte versuche es erneut.",
                     "Unexpected error. The session was not changed. Please try again.")) + T(" Einzelheiten stehen im Protokoll.",
                                                                                            " Details are in the log.")
            error = {"code": "intern", "severity": "fehler", "message": msg, "session_changed": touching}
        finally:
            job.segments = job.approved_text = job.speakers = job.edit = None   # Transkript, Hörproben und Bearbeitung verwerfen
            job.approve_opts = {}
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)
                if tmp.parent.name == SESSION_TEMP:
                    shutil.rmtree(tmp.parent, ignore_errors=True)
                    if not tmp.parent.exists():
                        self._note(None)                           # der Pfad der Session bleibt nicht länger stehen als nötig
            with job._cond:                                        # erst aufräumen, dann Endzustand und Endereignis in einem Zug
                job.state, job.error, job.result = state, error, result
                if state == "fertig": job.progress = 1.0
                job.finished = True
                job.emit(final=True, summary=job.summary(), error=error, result=result, warnings=list(job.warnings))

    @staticmethod
    def _clip_name(job: Job, n: int | None = None) -> str:
        """Name von Ergebnisdatei und Clip: Man sieht in Pro Tools, was Tiong gemacht hat. Kein Spurname, kein Sessionname,
        kein Inhalt; die vier Zeichen am Ende halten die Namen auseinander."""
        v = re.sub(r"[^A-Za-z0-9]+", "-", job.voice.id).strip("-") if job.voice is not None else ""
        if job.mode == "e":
            what = "Editor"
        elif job.mode in ("a", "b"):
            what = T("Verfremdet", "Disguised") + f"-{job.mode.upper()}_{v}"
        else:
            o = job.extract
            how = T("Isoliert", "Isolated") if o["output"] == "isolieren" else T("Vordergrund", "Foreground") + ("" if job.voice is not None else f"-{round(o['gain_db'])}dB")
            what = (T("Stimme", "Voice") + f"-{n}_" if n is not None else "") + how
            if job.voice is not None:
                what += "_" + T("verfremdet", "disguised") + f"-{v}"
        return f"Tiong_{what}_{job.id[:4]}"

    def _verify(self, job: Job, ctx, ins, final: np.ndarray, tmp: Path) -> dict:
        """Misst in Pro Tools nach, ob das Ergebnis samplegenau sitzt: neue Spur zurücklesen und mit dem Ergebnis vergleichen.

        Nur bei neuer Spur (kein Fader, keine Inserts). Auf der Quellspur lässt sich der Export nicht mit dem Ergebnis vergleichen.
        """
        if not ins.created_track:
            return {"verified": None, "position_offset_samples": None}
        if job._cancel.is_set():                                   # Dienstende: nicht noch einmal Pro Tools bemühen
            job.warn("position_ungeprueft", T("Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.",
                                                "Tiong could not verify that the result is sample-accurate. Please listen to the position."))
            return {"verified": False, "position_offset_samples": None}
        try:
            pad = min(VERIFY_PAD, ctx.sel_in)
            path = self.pt.bounce(ctx, tmp, ins.track_id, ctx.sel_in - pad, ctx.sel_in + len(final) + VERIFY_PAD, "pruefung_")
            got = wavio.read(path)[0]
            want = np.zeros((pad + len(final) + VERIFY_PAD, final.shape[1]), np.float32)
            want[pad:pad + len(final)] = wavio.quantize(final, ctx.subtype)
            if got.shape == want.shape:
                for off in sorted(range(-pad, VERIFY_PAD + 1), key=abs):
                    a, b = max(0, off), len(want) + min(0, off)
                    if np.max(np.abs(got[a:b] - want[a - off:b - off])) < 2e-4:
                        if off:
                            job.warn("position_abweichung", T(f"Achtung: Das Ergebnis sitzt in Pro Tools {abs(off)} Samples zu "
                                     f"{'spät' if off > 0 else 'früh'}. Bitte prüfe die Stelle und melde das der Technik.",
                                     f"Caution: the result sits {abs(off)} samples too {'late' if off > 0 else 'early'} in Pro Tools. "
                                     "Please check the position and report this to your technical support."))
                        return {"verified": off == 0, "position_offset_samples": off}
            job.warn("position_ungeprueft", T("Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.",
                                                "Tiong could not verify that the result is sample-accurate. Please listen to the position."))
        except Exception as ex:
            log.warning("Nachmessen gescheitert: %s", ex.code if isinstance(ex, errors.TiongError) else type(ex).__name__)
            job.warn("position_ungeprueft", T("Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.",
                                                "Tiong could not verify that the result is sample-accurate. Please listen to the position."))
        return {"verified": False, "position_offset_samples": None}

    # --- Stimme freistellen -----------------------------------------------------------
    def _analyze(self, job: Job, mono: np.ndarray, sr: int, lo: float, span: float) -> tuple[extract.Analysis, np.ndarray]:
        mix16 = audio.resample(mono, sr, extract.SR)
        return extract.Analysis(**self.vc.analyze(mix16, self._progress(job, lo, span), job._cancel.is_set)), mix16

    def _remember(self, job: Job, ctx, mono: np.ndarray):
        """Merkt die Stimme der markierten Stelle als Referenz fürs Freistellen. Sprechen dort zwei, gibt es einen Fehler statt einer schlechten Referenz."""
        self._step(job, "referenz", 0.3)
        secs = len(mono) / ctx.sample_rate
        if secs < self.cfg.reference_min_s:
            raise errors.TiongError("referenz_zu_kurz", T(f"Die markierte Stelle ist zu kurz für eine Referenz. Bitte markiere mindestens "
                                  f"{self.cfg.reference_min_s:.0f} Sekunden, in denen nur die gewünschte Person spricht.",
                                  f"The selection is too short for a reference. Please select at least {self.cfg.reference_min_s:.0f} seconds "
                                  "in which only the wanted person speaks."), 409)
        an, mix16 = self._analyze(job, mono[: int(self.cfg.reference_max_s * ctx.sample_rate)], ctx.sample_rate, 0.3, 0.6)
        found = extract.speakers(an, mix16)
        if len(found) > 1 and found[1].seconds >= 0.25 * found[0].seconds:
            raise errors.TiongError("referenz_mehrere_stimmen", T("In der markierten Stelle sprechen mehrere Personen. Für die Referenz brauche ich "
                                  "eine Stelle, an der nur die gewünschte Person spricht. Bitte markiere eine andere Stelle oder lass Tiong die "
                                  "Stimmen selbst erkennen.",
                                  "Several people are speaking in the selection. For the reference I need a section where only the wanted "
                                  "person speaks. Please select another section or let Tiong detect the voices itself."), 409)
        emb = self.vc.embed(mix16)
        if emb is None or not np.any(emb):
            raise errors.TiongError("keine_sprache_erkannt", T("In der markierten Stelle ist keine Stimme zu hören.", "No voice can be heard in the selection."), 409)
        self.reference = {"emb": np.asarray(emb, np.float32), "seconds": secs, "created": time.time()}
        log.debug("Job %s: Referenz gemerkt, %.1f s", job.id, secs)

    def _extract(self, job: Job, ctx, src: np.ndarray, mono: np.ndarray) -> np.ndarray:
        """Stimme freistellen: trennen, Person bestimmen (Referenz oder Auswahl), als Maske aufs Original legen, neu mischen."""
        self._step(job, "trennung", 0.06)
        t = time.perf_counter()
        opts, sr = job.extract, ctx.sample_rate
        if job.voice is not None:
            self._guard_reference(job, self.vc, mono, sr)
        an, mix16 = self._analyze(job, mono, sr, 0.06, 0.6 if job.voice is None else 0.4)
        job.timings["trennung"] = time.perf_counter() - t
        if opts["speaker"] == "alle":
            return self._extract_all(job, an, mix16, src, mono, sr)
        if opts["speaker"] == "referenz":
            ref = (self.reference or {}).get("emb")
            if ref is None:
                raise errors.TiongError("keine_referenz", T("Die Referenzstimme ist nicht mehr gemerkt. Bitte merke sie neu. Die Session wurde nicht verändert.",
                                                            "The reference voice is no longer remembered. Please remember it again. The session was not changed."), 409)
        else:
            job.speakers = extract.speakers(an, mix16)
            log.debug("Job %s: %s Stimmen erkannt, Sprechzeiten %s", job.id, len(job.speakers), [round(sp.seconds, 1) for sp in job.speakers])
            if len(job.speakers) < 2:
                raise errors.TiongError("nur_eine_stimme", T("Tiong hat in der markierten Stelle nur eine Stimme gefunden. Es gibt nichts freizustellen. "
                                      "Sprechen doch mehrere, dann klingen sie für Tiong zu ähnlich: Versuche es mit einer Referenz. "
                                      "Die Session wurde nicht verändert.",
                                      "Tiong found only one voice in the selection. There is nothing to isolate. If several people are speaking "
                                      "after all, they sound too similar for Tiong: try it with a reference. The session was not changed."), 409)
            job.choice_deadline = time.time() + self.cfg.approval_timeout_s
            self._step(job, "sprecherwahl", 0.68 if job.voice is None else 0.48)
            while not job._chosen.wait(min(1.0, max(0.01, job.choice_deadline - time.time()))):
                if time.time() >= job.choice_deadline:
                    raise errors.TiongError("auswahl_abgelaufen", T(f"Es wurde {int(self.cfg.approval_timeout_s // 60)} Minuten lang keine Stimme gewählt. "
                                          "Die Hörproben wurden verworfen, die Session wurde nicht verändert. Bitte starte den Auftrag neu.",
                                          f"No voice was chosen for {int(self.cfg.approval_timeout_s // 60)} minutes. The previews were discarded, "
                                          "the session was not changed. Please start the job again."), 408)
            if job._cancel.is_set():
                raise errors.cancelled()
            ref = job.speakers[job.chosen].centroid
            job.speakers = None                                    # Hörproben werden nicht länger gebraucht
        tgt16, found, both = extract.target(an, ref, mix16, gaps=opts["output"] == "vordergrund" and job.voice is None)
        del an
        log.debug("Job %s: Zielstimme spricht %.1f s, davon %.1f s gleichzeitig mit anderen", job.id, found, both)
        if found < 0.5:
            raise errors.TiongError("stimme_nicht_gefunden", T("Die Referenzstimme kommt in der markierten Stelle nicht vor – oder sie klingt dort zu "
                                  "anders (anderes Mikrofon, Telefon, viel Hall). Die Session wurde nicht verändert. Bitte merke eine Referenz "
                                  "aus derselben Aufnahme oder lass Tiong die Stimmen selbst erkennen.",
                                  "The reference voice does not occur in the selection – or it sounds too different there (other microphone, "
                                  "phone, much reverb). The session was not changed. Please remember a reference from the same recording or "
                                  "let Tiong detect the voices itself."), 409)
        M = extract.mask(mix16, tgt16, sr, len(mono))
        rest = 0.0 if opts["output"] == "isolieren" else 10 ** (-opts["gain_db"] / 20)
        replacement = None
        if job.voice is not None:                                  # nur die freigestellte Person verfremden, der Rest bleibt, wie er ist
            self._step(job, "umwandlung", 0.5)
            t = time.perf_counter()
            solo = extract.target_fullband(mono, M, sr)
            y = self.vc.convert(audio.resample(solo, sr, self.vc.sample_rate), job.voice, self._progress(job, 0.5, 0.4), job._cancel.is_set)
            job.timings["umwandlung"] = time.perf_counter() - t
            replacement = audio.match_level(audio.fit_length(audio.resample(y, self.vc.sample_rate, sr), len(mono)), solo)
            rest = 1.0 if opts["output"] == "vordergrund" else 0.0   # mit Verfremdung: Rest unverändert dazu, oder nur die neue Stimme
            job.warn("rest_enthaelt_original", T("Achtung, Quellenschutz: Das Trennen gelingt nie vollständig. Im unveränderten Rest kann die "
                     "Originalstimme der verfremdeten Person leise weiter zu hören sein. Bitte höre die Stelle genau ab, bevor sie gesendet wird.",
                     "Caution, source protection: separation is never complete. In the unchanged rest, the original voice of the disguised "
                     "person may still be faintly audible. Please listen to the section carefully before it is broadcast.")) if rest else None
        self._step(job, "mischung", 0.92)
        t = time.perf_counter()
        out = extract.remix(src if src.ndim == 2 else src[:, None], M, sr, rest, replacement)
        job.timings["mischung"] = time.perf_counter() - t
        if both >= 0.5:                                            # ehrlich sagen, wo das Ergebnis am schwächsten ist
            job.warn("ueberlappung", T(f"In {timing.sekunden(both)} sprechen die gewählte Person und andere gleichzeitig. Dort ist die Trennung "
                     "nie vollständig: Bitte höre diese Stellen gegen.",
                     f"For {timing.sekunden(both)} the chosen person and others speak at the same time. There the separation is never "
                     "complete: please check these passages by listening."))
        return out

    def _extract_all(self, job: Job, an, mix16: np.ndarray, src: np.ndarray, mono: np.ndarray, sr: int) -> list:
        """Jede erkannte Stimme für sich, in der Reihenfolge der Sprechzeit: [(Nummer, Ton), …]. Jede kommt auf eine eigene Spur.
        Wie beim einzelnen Freistellen gilt die gewählte Ausgabe: isoliert oder im Vordergrund mit dem eingestellten Abstand."""
        opts = job.extract
        rest = 0.0 if opts["output"] == "isolieren" else 10 ** (-opts["gain_db"] / 20)
        sps = extract.speakers(an, mix16)
        log.debug("Job %s: %s Stimmen erkannt, Sprechzeiten %s", job.id, len(sps), [round(sp.seconds, 1) for sp in sps])
        self._step(job, "mischung", 0.7)
        outs, both_max = [], 0.0
        for sp in sps:
            if job._cancel.is_set():
                raise errors.cancelled()
            tgt16, found, both = extract.target(an, sp.centroid, mix16, gaps=opts["output"] == "vordergrund")
            if found >= 0.5:
                outs.append((sp.index + 1, extract.remix(src if src.ndim == 2 else src[:, None], extract.mask(mix16, tgt16, sr, len(mono)), sr, rest)))
                both_max = max(both_max, both)
            job.progress = 0.7 + 0.22 * (sp.index + 1) / len(sps); job.emit(force=False)
        if len(outs) < 2:
            raise errors.TiongError("nur_eine_stimme", T("Tiong hat in der markierten Stelle nur eine Stimme gefunden. Es gibt nichts aufzuteilen. "
                                  "Sprechen doch mehrere, dann klingen sie für Tiong zu ähnlich. Die Session wurde nicht verändert.",
                                  "Tiong found only one voice in the selection. There is nothing to split. If several people are speaking after "
                                  "all, they sound too similar for Tiong. The session was not changed."), 409)
        if both_max >= 0.5:
            job.warn("ueberlappung", T(f"In bis zu {timing.sekunden(both_max)} sprechen mehrere gleichzeitig. Dort ist die Trennung nie vollständig: "
                     "Auf einer Spur können Reste der anderen Stimmen zu hören sein. Bitte höre diese Stellen gegen.",
                     f"For up to {timing.sekunden(both_max)} several people speak at the same time. There the separation is never complete: "
                     "remnants of the other voices may be audible on a track. Please check these passages by listening."))
        if opts["output"] == "isolieren":
                job.warn("stimmen_nicht_summe", T("Die Spuren enthalten nur die Stimmen. Pausen, Raumton und Geräusche zwischen den Stimmen liegen auf keiner "
                     "der Spuren; zusammen ergeben sie deshalb nicht genau das Original.",
                     "The tracks contain only the voices. Pauses, room tone and noise between the voices are on none of the tracks; together "
                     "they therefore do not add up exactly to the original."))
        return outs

    # --- Editor (Expertenmodus) ---------------------------------------------------------
    def _edit(self, job: Job, ctx, src: np.ndarray, mono: np.ndarray) -> np.ndarray:
        """Ebenen berechnen, auf die Bearbeitung warten, rendern. Alles bleibt im Arbeitsspeicher."""
        self._step(job, "analyse", 0.05)
        t, sr = time.perf_counter(), ctx.sample_rate
        clean = audio.fit_length(audio.resample(self.vc.denoise(audio.resample(mono, sr, DENOISE_SR)), DENOISE_SR, sr), len(mono))
        if job._cancel.is_set():
            raise errors.cancelled()
        job.progress = 0.25; job.emit(force=False)
        an, mix16 = self._analyze(job, mono, sr, 0.25, 0.55)
        n_fft, hop = extract._grid(sr)
        X = stft(mono, sr, nperseg=n_fft, noverlap=n_fft - hop)[2]
        S = editor.speech_ratio(X, stft(clean, sr, nperseg=n_fft, noverlap=n_fft - hop)[2])
        del clean
        # Jede Ebene geht sofort in die sparsame Form des Editors; nie liegen alle Masken zugleich im Speicher.
        ed = editor.Edit(src, sr, {"geraeusch": 1.0 - S}, {"geraeusch": ("Geräusch", "Noise")})
        sps = extract.speakers(an, mix16)
        n = 0
        for sp in sps if len(sps) >= 2 else []:
            if job._cancel.is_set():
                raise errors.cancelled()
            tgt16, found, _ = extract.target(an, sp.centroid, mix16, gaps=False)
            if found < 0.5:
                continue
            m = S * extract.mask(mix16, tgt16, sr, len(mono))[:, :S.shape[1]]
            if editor.share(m, X) >= editor.MIN_SHARE:                  # Gruppen ohne nennenswerten Anteil gehen im Rest auf
                n += 1
                ed.add(f"stimme{n}", m, ("Stimme " + str(n), "Voice " + str(n)))
            del m
        if n < 2:                                                    # eine Person (oder keine Trennung): eine Ebene „Sprache“
            for k in [k for k in ed.names if k.startswith("stimme")]:
                ed.remove(k)
            ed.add("stimme1", S, ("Sprache", "Speech"))
        else:
            ed.rest_name = ("Rest (Überlappung, Raum)", "Rest (overlap, room)")
        del an, mix16, X, S
        job.edit = ed
        job.timings["analyse"] = time.perf_counter() - t
        log.debug("Job %s: Editor bereit, Ebenen %s, %.1f s", job.id, list(job.edit.names), job.timings["analyse"])
        job.edit_deadline = time.time() + self.cfg.editor_timeout_s
        self._step(job, "bearbeitung", 0.9)
        while not job._approved.wait(min(1.0, max(0.01, job.edit_deadline - time.time()))):
            if time.time() >= job.edit_deadline:
                raise errors.TiongError("bearbeitung_abgelaufen", T(f"Die Bearbeitung war {int(self.cfg.editor_timeout_s // 60)} Minuten lang unverändert "
                                      "und wurde verworfen. Die Session wurde nicht verändert.",
                                      f"The editing was unchanged for {int(self.cfg.editor_timeout_s // 60)} minutes and was discarded. "
                                      "The session was not changed."), 408)
        if job._cancel.is_set():
            raise errors.cancelled()
        t = time.perf_counter()
        out = job.edit.render(cancelled=job._cancel.is_set)
        job.timings["rendern"] = time.perf_counter() - t
        job.edit = None
        return out

    def _editing(self, job_id: str) -> tuple[Job, editor.Edit]:
        """Auftrag und Bearbeitung, einmal gelesen: _run kann job.edit jederzeit verwerfen. Jeder Zugriff verlängert die Frist."""
        j = self.get(job_id)
        ed = j.edit
        if j.state != "bearbeitung" or ed is None or j._approved.is_set():
            raise errors.TiongError("keine_bearbeitung", T("Dieser Auftrag ist gerade nicht im Editor.", "This job is not in the editor right now."), 409)
        j.edit_deadline = time.time() + self.cfg.editor_timeout_s       # wer arbeitet oder abhört, verliert die Bearbeitung nicht
        return j, ed

    def _info(self, j: Job, ed: editor.Edit) -> dict:
        sr, (pre, _) = ed.sr, j.handles
        return {**ed.public(), "selection_s": [round(pre / sr, 3), round((pre + j.context["frames"]) / sr, 3)],
                "remaining_s": max(0, round(j.edit_deadline - time.time()))}

    def editor_info(self, job_id: str) -> dict:
        return self._info(*self._editing(job_id))

    def _change(self, job_id: str, fn) -> dict:
        """Ändert die Bearbeitung – nie gleichzeitig mit dem Abschließen: Was angenommen wird, kommt auch ins Ergebnis."""
        j, ed = self._editing(job_id)
        with j._cond:
            if j._approved.is_set() or j.state != "bearbeitung":
                raise errors.TiongError("keine_bearbeitung", T("Die Bearbeitung ist schon abgeschlossen; diese Änderung wurde nicht übernommen.",
                                                               "The editing is already finished; this change was not applied."), 409)
            fn(ed)
        return self._info(j, ed)

    def editor_apply(self, job_id: str, op: dict) -> dict:
        return self._change(job_id, lambda ed: ed.apply(op))

    def editor_undo(self, job_id: str, redo: bool = False) -> dict:
        def step(ed):
            if not (ed.redo_op() if redo else ed.undo()):
                raise errors.TiongError("nichts_rueckgaengig", T("Es gibt nichts wiederherzustellen." if redo else "Es gibt nichts rückgängig zu machen.",
                                                                 "There is nothing to redo." if redo else "There is nothing to undo."), 409)
        return self._change(job_id, step)

    def editor_audio(self, job_id: str, part: str, t0: float, t1: float) -> bytes:
        j, ed = self._editing(job_id)
        return wavio.encode(ed.part(part, t0, t1), ed.sr, "FLOAT")

    def editor_loudness(self, job_id: str, t0: float | None, t1: float | None, max_db: float, window_s: float = 0.7,
                        target_lufs: float | None = -23.0) -> dict:
        """Vorschlag für die Gainline „alle“ (Lautheit ausgleichen); setzt nichts."""
        j, ed = self._editing(job_id)
        return ed.loudness_suggestion(t0, t1, max_db, window_s, target_lufs, cancelled=j._cancel.is_set)

    def editor_finish(self, job_id: str) -> Job:
        j, _ = self._editing(job_id)
        with j._cond:
            if j.state != "bearbeitung" or j._approved.is_set():
                raise errors.TiongError("keine_bearbeitung", T("Dieser Auftrag ist gerade nicht im Editor.", "This job is not in the editor right now."), 409)
            j._approved.set()
        return j

    def _way_a(self, job: Job, ctx, mono: np.ndarray) -> np.ndarray:
        self._step(job, "umwandlung", 0.08)
        t = time.perf_counter()
        self._guard_reference(job, self.vc, mono, ctx.sample_rate)
        x = audio.resample(mono, ctx.sample_rate, self.vc.sample_rate)
        y = self.vc.convert(x, job.voice, self._progress(job, 0.08, 0.85), job._cancel.is_set)
        job.timings["umwandlung"] = time.perf_counter() - t
        y = audio.resample(y, self.vc.sample_rate, ctx.sample_rate)
        if abs(len(y) - ctx.frames) > max(0.1 * ctx.sample_rate, 0.02 * ctx.frames):       # Rundung ja, fehlende Teile nein
            log.warning("Umwandlung: %s statt %s Samples", len(y), ctx.frames)
            raise errors.TiongError("umwandlung_fehlgeschlagen", T("Die Umwandlung hat nicht die ganze markierte Stelle geliefert. Es wurde "
                                  "nichts eingesetzt, die Session wurde nicht verändert. Bitte versuche es erneut.",
                                  "The conversion did not cover the whole selection. Nothing was inserted, the session was not changed. "
                                  "Please try again."), 500)
        y = audio.fit_length(y, ctx.frames)                        # exakt die Selektionslänge
        return audio.match_level(y, mono)

    @staticmethod
    def _snap(piece, mono: np.ndarray, sr: int, ref: float):
        """Grenzen eines Abschnitts aus der Spracherkennung auf den hörbaren Anfang und das hörbare Ende im Original ziehen
        (die Zeitmarken der Erkennung schließen oft Pausen mit ein)."""
        a, b, x = piece
        i0, i1 = int(round(a * sr)), min(int(round(b * sr)), len(mono))
        if i1 - i0 < int(0.1 * sr):
            return piece
        s0, s1 = audio.active_span(mono[i0:i1], sr, ref_rms=ref)
        return ((i0 + s0) / sr, (i0 + s1) / sr, x)

    def _way_b(self, job: Job, ctx, mono: np.ndarray) -> np.ndarray:
        self._step(job, "erkennung", 0.06)
        t = time.perf_counter()
        self._guard_reference(job, self.tts, mono, ctx.sample_rate)
        job.segments = self.asr.transcribe(audio.resample(mono, ctx.sample_rate, self.asr.sample_rate), self._progress(job, 0.06, 0.3), job._cancel.is_set,
                                           language=job.language)
        job.timings["erkennung"] = time.perf_counter() - t
        if not job.segments:
            raise errors.TiongError("keine_sprache_erkannt", T("Im markierten Bereich wurde keine Sprache erkannt. Die Session wurde nicht "
                                  "verändert. Bitte prüfe die Markierung oder nimm Weg A.",
                                  "No speech was recognized in the selection. The session was not changed. Please check the selection "
                                  "or use Method A."), 409)
        job.approval_deadline = time.time() + self.cfg.approval_timeout_s
        self._step(job, "freigabe", 0.4)
        while not job._approved.wait(min(1.0, max(0.01, job.approval_deadline - time.time()))):    # ohne Freigabe keine Synthese
            if time.time() < job.approval_deadline:
                continue
            raise errors.TiongError("freigabe_abgelaufen", T(f"Das Transkript wurde {int(self.cfg.approval_timeout_s // 60)} Minuten lang nicht "
                                  "freigegeben und zum Schutz der Quelle verworfen. Die Session wurde nicht verändert. Bitte starte den Auftrag neu.",
                                  f"The transcript was not approved for {int(self.cfg.approval_timeout_s // 60)} minutes and was discarded to "
                                  "protect the source. The session was not changed. Please start the job again."), 408)
        if job._cancel.is_set():
            raise errors.cancelled()
        slots = [sl for sl in job.approve_opts.get("slots", []) if sl[2]]   # genau der Wortlaut, der freigegeben wurde
        pron = self.settings.data.get("pronunciation") or {}
        log.debug("Job %s: Klang %s", job.id, self.settings.data["speech"])
        self._step(job, "synthese", 0.45)
        t = time.perf_counter()
        pieces = []
        for i, (a, b, text) in enumerate(slots):                   # jeder Abschnitt für sich: er kommt an seine Stelle im Original
            prog = self._progress(job, 0.45 + 0.48 * i / len(slots), 0.48 / len(slots))
            y = self.tts.synthesize(normalize_text(text, job.language, pron), job.voice, prog, job._cancel.is_set,   # nur Text geht hinein
                                    style=dict(self.settings.data["speech"]), language=job.language)
            for code, wtext in getattr(self.tts, "last_warnings", []):
                job.warn(code, T(f"Abschnitt {i + 1}: ", f"Section {i + 1}: ") + wtext if len(slots) > 1 else wtext)
            y = audio.resample(y, self.tts.sample_rate, ctx.sample_rate)
            y0, y1 = audio.active_span(y, ctx.sample_rate)          # Stille, die die Synthese an den Rändern mitbringt, verschiebt sonst alles
            pieces.append((a, b, y[y0:y1]))
        job.timings["synthese"] = time.perf_counter() - t
        ref = audio.loudest_rms(mono, ctx.sample_rate)
        pieces = [self._snap(p, mono, ctx.sample_rate, ref) for p in pieces]
        for i, (a, b, x) in enumerate(pieces):                      # nur Zeiten, nie Wortlaut
            log.debug("Job %s: Abschnitt %s im Original %.2f–%.2f s (%.2f s), gesprochen %.2f s", job.id, i + 1, a, b, b - a, len(x) / ctx.sample_rate)
        for i, (a, b, x) in enumerate(pieces):                      # entgleiste Synthese nie einsetzen: lieber ehrlich abbrechen
            said = len(x) / ctx.sample_rate
            if said > max(2.5 * (b - a), (b - a) + 3.0):
                raise errors.TiongError("synthese_entgleist", T(f"Abschnitt {i + 1} wurde nicht sauber gesprochen: Die Ersatzstimme brauchte "
                                      f"{timing.sekunden(said)} statt etwa {timing.sekunden(b - a)}. Es wurde nichts eingesetzt, die Session "
                                      "wurde nicht verändert. Bitte versuche es erneut, nimm eine andere Stimme oder teile den Abschnitt "
                                      "im Transkript anders auf.",
                                      f"Section {i + 1} was not spoken cleanly: the replacement voice took {timing.sekunden(said)} instead of "
                                      f"about {timing.sekunden(b - a)}. Nothing was inserted, the session was not changed. Please try again, "
                                      "choose another voice or split the section differently in the transcript."), 500)
        log.debug("Job %s: Länge %s", job.id, job.approve_opts.get("timing"))
        if job.approve_opts.get("timing") == "natuerlich":
            y = timing.natural(pieces, ctx.sample_rate, ctx.frames)
            dev = (len(y) - ctx.frames) / ctx.sample_rate
            if abs(dev) >= 0.05:
                job.warn("laenge_weicht_ab", T(f"Die neue Fassung ist {timing.sekunden(dev)} {'länger' if dev > 0 else 'kürzer'} als die markierte Stelle "
                         "(natürliche Sprechlänge).",
                         f"The new version is {timing.sekunden(dev)} {'longer' if dev > 0 else 'shorter'} than the selection "
                         "(natural speaking length)."))
            return audio.match_level(y, mono)
        al = timing.align(pieces, ctx.sample_rate, ctx.frames)       # Tempo wie im Original, jeder Satz möglichst unter seinem Original
        log.debug("Job %s: Tempo %.3f, Faktoren %s, Versatz %s s, Schlussstauchung %.3f", job.id, al.tempo, al.factors, al.offsets, al.squeeze)
        if not self.cfg.stretch_min - 1e-6 <= al.tempo * al.squeeze <= self.cfg.stretch_max + 1e-6:
            f = al.tempo * al.squeeze
            pct = round(abs(1 / f - 1) * 100)
            job.warn("tempo_stark_veraendert", T(f"Damit die neue Fassung im Tempo des Originals spricht und genau so lang ist wie die markierte Stelle, "
                     f"spricht die Ersatzstimme {pct} Prozent {'schneller' if f < 1 else 'langsamer'} als von Natur aus. Das kann hörbar sein."
                     + (" Kürze bei Bedarf den Text." if f < 1 else ""),
                     f"So that the new version matches the pace of the original and is exactly as long as the selection, the replacement "
                     f"voice speaks {pct} percent {'faster' if f < 1 else 'slower'} than it naturally would. This may be audible."
                     + (" Shorten the text if needed." if f < 1 else "")))
        late = max(al.offsets, default=0.0)
        if late >= 2.0:                                             # leichter Versatz ist gewollt erlaubt
            job.warn("versatz", T(f"Ein Satz beginnt bis zu {timing.sekunden(late)} später als im Original, weil die Sätze davor länger sind. "
                     "Kürze bei Bedarf den Text davor.",
                     f"A sentence starts up to {timing.sekunden(late)} later than in the original because the sentences before it are "
                     "longer. Shorten the text before it if needed."))
        y = al.audio
        return audio.match_level(y, mono)                          # nur die Lautstärke orientiert sich an der Quelle
