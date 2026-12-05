"""Job-Ablauf: genau ein Job zur Zeit, Fortschritt als Ereignisse, sauberer Abbruch, Aufräumen.

Datenschutz: Das Original verlässt das Pro-Tools-Projekt nicht. Der Zwischenordner für den Export liegt im
Session-Ordner selbst (SESSION_TEMP); die Export-Datei wird sofort nach dem Einlesen gelöscht, danach existieren
Quelle und Transkript ausschließlich im Arbeitsspeicher. Nur wenn der Session-Ordner nicht beschreibbar ist,
weicht Tiong auf den eigenen Temp-Ordner aus und meldet das. Die Session wird
erst im letzten Schritt („einsetzen“) verändert; bis dahin lässt ein Abbruch sie unberührt.
"""
from __future__ import annotations
import logging, os, re, shutil, threading, time, uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import numpy as np
from . import audio, errors, timing, wavio
from .engines import Voice
from .textnorm_de import normalisiere

log = logging.getLogger("tiong.jobs")
STEPS = {"a": ("export", "umwandlung", "einsetzen"), "b": ("export", "erkennung", "freigabe", "synthese", "einsetzen")}
ACTIVE = ("export", "umwandlung", "erkennung", "freigabe", "synthese", "wartet", "einsetzen")
STATE_TEXT = {"export": "Bereich wird aus Pro Tools geholt", "umwandlung": "Stimme wird umgewandelt", "erkennung": "Sprache wird erkannt",
              "freigabe": "Transkript wartet auf Freigabe", "synthese": "Text wird neu gesprochen", "einsetzen": "Ergebnis wird eingesetzt",
              "wartet": "Wartet: Bitte stoppe die Wiedergabe in Pro Tools, dann setzt Tiong das Ergebnis ein",
              "fertig": "Fertig", "fehler": "Fehler", "abgebrochen": "Abgebrochen"}
PROTECTION = {
    "a": {"schuetzt": ["Klangfarbe der Stimme"], "schuetzt_nicht": ["Wortwahl", "Dialekt und Akzent", "Sprechmelodie und Tempo", "Pausen und Atmer"]},
    "b": {"schuetzt": ["Klangfarbe der Stimme", "Sprechmelodie und Tempo", "Pausen und Atmer", "Dialekt und Akzent in der Aussprache"],
          "schuetzt_nicht": ["Wortwahl und Inhalt, soweit sie im Transkript nicht geändert werden"]},
}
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
    voice: Voice
    placement: str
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

    @property
    def active(self) -> bool: return self.state in ACTIVE

    def _where(self) -> dict:
        steps, state = STEPS[self.mode], self.state            # einmal lesen: der Zustand kann sich währenddessen ändern
        at = "einsetzen" if state == "wartet" else state           # Warten gehört zum Schritt „Einsetzen“
        return {"state": state, "state_text": STATE_TEXT[state], "progress": round(self.progress, 3),
                "step": steps.index(at) + 1 if at in steps else None, "steps": len(steps),
                "elapsed_s": round(time.time() - self.created, 1)}

    def summary(self) -> str:
        """Ein Satz zum Vorlesen (Screenreader, Sprachbedienung)."""
        w = self._where()
        if self.state == "fertig" and self.result:
            ort = f"auf der neuen Spur „{self.result['track']}“" if self.result["placement"] == "new_track" else f"auf der Spur „{self.result['track']}“"
            extra = f" Es gibt {len(self.warnings)} Hinweis{'e' if len(self.warnings) != 1 else ''}." if self.warnings else ""
            return f"Fertig. Das Ergebnis liegt {ort}.{extra}"
        if self.state == "fehler" and self.error:
            return "Fehler. " + self.error["message"]
        if self.state == "abgebrochen":
            return "Abgebrochen. Die Session wurde nicht verändert."
        return f"Schritt {w['step']} von {w['steps']}: {w['state_text']}, {round(self.progress * 100)} Prozent."

    def public(self) -> dict:
        return {"id": self.id, "mode": self.mode, "voice": self.voice.public(), "placement": self.placement, **self._where(),
                "summary": self.summary(), "active": self.active, "warnings": list(self.warnings),
                "error": self.error, "context": self.context, "result": self.result, "protection": PROTECTION[self.mode],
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
            job.warn("zwischenordner_ausserhalb", "Der Session-Ordner ist nicht beschreibbar. Für den Export hat Tiong kurz einen eigenen "
                     "Zwischenordner außerhalb des Projekts benutzt; die Datei wurde sofort wieder gelöscht.")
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
                j.segments = j.approved_text = None
                inserting = j.state == "einsetzen"
            if inserting and self._thread is not None:
                # Mitten im Einsetzen wird nichts abgerissen: Eine halb angelegte Spur oder eine unter Pro Tools gelöschte Datei
                # wäre schlimmer als ein paar Sekunden Wartezeit. Das Nachmessen danach bricht bei gesetzter Abbruch-Marke ab.
                log.info("Dienstende während des Einsetzens: warte auf Pro Tools")
                self._thread.join(SHUTDOWN_WAIT_S)
        self.purge_temp()

    # --- Steuerung --------------------------------------------------------------------
    def start(self, mode: str, voice: Voice, placement: str) -> Job:
        if mode not in ("a", "b") or placement not in ("new_track", "replace"):
            raise errors.invalid("Unbekannter Weg oder unbekannte Platzierung.")
        with self._lock:
            if self.current and self.current.active:
                raise errors.busy()
            job = Job(id=uuid.uuid4().hex[:12], mode=mode, voice=voice, placement=placement)
            self.current = job
            self._thread = threading.Thread(target=self._run, args=(job,), name="tiong-job", daemon=True)
            self._thread.start()
            return job

    def get(self, job_id: str) -> Job:
        j = self.current
        if not j or j.id != job_id:
            raise errors.TiongError("job_unbekannt", "Diesen Auftrag gibt es nicht (mehr). Bitte starte einen neuen.", 404)
        return j

    def cancel(self, job_id: str) -> Job:
        j = self.get(job_id)
        with j._cond:                                              # Prüfung und Abbruch-Marke in einem Zug – siehe _step()
            if not j.active:
                raise errors.TiongError("nicht_aktiv", "Dieser Auftrag läuft nicht mehr. Es gibt nichts abzubrechen.", 409)
            if j.state == "einsetzen":
                raise errors.TiongError("nicht_abbrechbar", "Das Ergebnis wird gerade eingesetzt. Dieser Schritt lässt sich nicht abbrechen. "
                                      "Du kannst ihn danach in Pro Tools rückgängig machen.", 409)
            j._cancel.set(); j._approved.set()
        return j

    def _editable(self, job_id: str) -> Job:
        j = self.get(job_id)
        if j.state != "freigabe" or j.segments is None or j._approved.is_set():     # nach der Freigabe ändert niemand mehr den Text
            raise errors.TiongError("kein_transkript", "Für diesen Auftrag liegt gerade kein Transkript vor. Ein Transkript gibt es nur "
                                  "in Weg B, solange der Auftrag auf die Freigabe wartet.", 409)
        return j

    def transcript(self, job_id: str) -> list[dict]:
        j = self._editable(job_id)
        off = j.context["sel_in"] / j.context["sample_rate"]
        return [{"index": i, "start": s.start, "end": s.end, "session_start_s": round(off + s.start, 3), "text": s.text}
                for i, s in enumerate(j.segments)]

    def set_transcript(self, job_id: str, texts: list[str]) -> Job:
        j = self._editable(job_id)
        if len(texts) != len(j.segments):
            raise errors.invalid(f"Das Transkript hat {len(j.segments)} Abschnitte, geschickt wurden {len(texts)}. Bitte schicke für jeden Abschnitt einen Text.")
        if any(len(str(t)) > MAX_SEGMENT_CHARS for t in texts):
            raise errors.invalid(f"Ein Abschnitt ist zu lang. Erlaubt sind höchstens {MAX_SEGMENT_CHARS} Zeichen je Abschnitt.")
        for seg, t in zip(j.segments, texts):
            seg.text = str(t)
        j.approval_deadline = time.time() + self.cfg.approval_timeout_s      # wer am Text arbeitet, verliert ihn nicht an die Frist
        return j

    def approve(self, job_id: str, timing_mode: str = "cliplaenge") -> Job:
        j = self.get(job_id)
        if j.state != "freigabe":
            raise errors.TiongError("keine_freigabe_noetig", "Dieser Auftrag wartet nicht auf eine Freigabe.", 409)
        if timing_mode not in TIMINGS:
            raise errors.invalid("Unbekannte Länge. Möglich sind „cliplaenge“ (so lang wie die markierte Stelle) und „natuerlich“ (natürliche Sprechlänge).")
        with j._cond:                                              # Prüfen, Text einfrieren und freigeben sind unteilbar
            if j.state != "freigabe" or j._approved.is_set():
                raise errors.TiongError("keine_freigabe_noetig", "Dieser Auftrag wartet nicht auf eine Freigabe.", 409)
            texts = [" ".join(s.text.split()) for s in j.segments or []]      # Tabulatoren und Zeilenumbrüche werden Leerzeichen
            if not any(texts):
                raise errors.TiongError("transkript_leer", "Das Transkript ist leer. Bitte trage den Text ein, der gesprochen werden soll, oder brich den Auftrag ab.", 409)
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
                raise errors.TiongError("wiedergabe_laeuft", f"In Pro Tools lief die Wiedergabe länger als {PLAYBACK_WAIT_S // 60} Minuten. "
                                      "Das Ergebnis wurde verworfen, die Session wurde nicht verändert. Bitte starte den Auftrag erneut.", 409)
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
            job.warn("stimmvergleich_nicht_moeglich", "Tiong konnte nicht prüfen, ob die Ersatzstimme der Stimme im O-Ton gleicht "
                     "(die Stelle ist dafür zu kurz). Bitte achte selbst darauf, dass die Ersatzstimme nicht von der Quelle stammt.")
            return
        if sim >= self.cfg.same_speaker_threshold:
            log.warning("Job %s: Referenzstimme gleicht der Quelle (%.2f)", job.id, sim)
            raise errors.TiongError("original_als_referenz", "Die gewählte Ersatzstimme klingt wie die Stimme im O-Ton. Zum Schutz der Quelle "
                                  "verarbeitet Tiong das nicht. Bitte wähle eine andere Stimme. Ist die Stelle schon mit dieser Stimme verfremdet, "
                                  "mache zuerst das Einsetzen in Pro Tools rückgängig. Die Session wurde nicht verändert.", 409)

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
            if ctx.frames / ctx.sample_rate > self.cfg.max_seconds:
                raise errors.TiongError("selektion_zu_lang", f"Der markierte Bereich ist länger als {int(self.cfg.max_seconds // 60)} Minuten. "
                                      "Bitte markiere einen kürzeren Abschnitt. Die Session wurde nicht verändert.", 409)
            tmp = self._job_dir(job, ctx)
            ctx, src_path = self.pt.resolve_source(ctx, tmp)       # bei mehreren Spuren in der Region: die mit Ton
            job.context = ctx.public()
            try:
                src, sr, _ = wavio.read(src_path)
            finally:
                Path(src_path).unlink(missing_ok=True)             # das Original bleibt nur im Arbeitsspeicher
            if sr != ctx.sample_rate or len(src) != ctx.frames:
                log.warning("Export: %s statt %s Samples", len(src), ctx.frames)
                raise errors.TiongError("export_laenge", "Pro Tools hat nicht genau den markierten Bereich geliefert. Es wurde nichts "
                                      "eingesetzt, die Session wurde nicht verändert. Bitte versuche es erneut.", 502)
            job.timings["export"] = time.perf_counter() - t0
            mono = audio.to_mono(src)
            del src
            out = self._way_a(job, ctx, mono) if job.mode == "a" else self._way_b(job, ctx, mono)
            src_rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float64)))) if len(mono) else 0.0
            out_rms = float(np.sqrt(np.mean(np.square(out, dtype=np.float64)))) if len(out) else 0.0
            if not len(out) or not np.isfinite(out).all() or (src_rms > 1e-4 and out_rms < src_rms * MIN_LEVEL_RATIO):
                raise errors.TiongError("ergebnis_unbrauchbar", "Das Ergebnis ist leer oder fehlerhaft. Es wurde nichts eingesetzt, die Session "
                                      "wurde nicht verändert. Bitte versuche es erneut; bleibt der Fehler, wende dich an die Technik.", 500)
            del mono
            out, lowered = audio.peak_guard(audio.fade_edges(out, ctx.sample_rate))
            if lowered < -0.05:
                job.warn("pegelschutz", f"Das Ergebnis ist {abs(lowered):.1f}".replace(".", ",") + " Dezibel leiser als das Original, damit es nicht übersteuert. "
                         "Das Original ist dichter ausgesteuert als die neue Stimme. Bitte gleiche den Pegel bei Bedarf am Clip an.")
            placement = job.placement
            if placement == "replace" and len(out) > ctx.frames:
                placement = "new_track"
                job.warn("ausweichspur", "Das Ergebnis ist länger als die markierte Stelle. Damit nichts überschrieben wird, liegt es auf einer neuen Spur.")
            elif placement == "replace" and len(out) < ctx.frames:   # sonst bliebe hinter dem Ergebnis die Originalstimme stehen
                fehlt = (ctx.frames - len(out)) / ctx.sample_rate
                out = audio.fit_length(out, ctx.frames)
                job.warn("mit_stille_aufgefuellt", f"Das Ergebnis ist kürzer als die markierte Stelle. Die letzten {timing.sekunden(fehlt)} "
                         "wurden mit Stille gefüllt, damit vom Original nichts stehen bleibt.")
            res_path = tmp / f"Tiong_{job.id[:6]}.wav"             # neutraler Name: Datei und Clip tragen keinen Spurnamen
            final = audio.to_channels(out, ctx.channels)
            wavio.write(res_path, final, ctx.sample_rate, ctx.subtype)
            while True:
                # Wer in Pro Tools weiterarbeitet, soll sein Ergebnis nicht verlieren: Läuft die Wiedergabe, wartet Tiong.
                self._wait_for_stop(job)
                with job._cond:                                    # ab hier nicht mehr abbrechbar; cancel() sieht denselben Stand
                    if job._cancel.is_set():
                        raise errors.cancelled()
                    job.state, job.progress = "einsetzen", 0.97
                job.emit()
                touching = True
                try:
                    ins = self.pt.insert(ctx, res_path, placement)
                    break
                except errors.TiongError as ex:                    # Wiedergabe genau zwischen Prüfung und Einsetzen gestartet:
                    if ex.code != "wiedergabe_laeuft":             # insert() hat dann noch nichts verändert – weiter warten
                        raise
                    touching = False
            for code, wtext in ins.warnings:
                job.warn(code, wtext)
            result = {"placement": ins.placement, "track": ins.track_name, "start_sample": ins.start, "frames": len(final),
                      "selection_frames": ctx.frames, "deviation_samples": len(final) - ctx.frames,
                      "seconds": round(len(final) / ctx.sample_rate, 3), **self._verify(job, ctx, ins, final, tmp)}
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
            msg = ("Unerwarteter Fehler beim Einsetzen. Die Session kann verändert sein: Bitte prüfe in Pro Tools, ob eine Spur mit der Endung "
                   "„.tiong“ oder ein neuer Clip entstanden ist." if touching else "Unerwarteter Fehler. Die Session wurde nicht verändert. "
                   "Bitte versuche es erneut.") + " Einzelheiten stehen im Protokoll."
            error = {"code": "intern", "severity": "fehler", "message": msg, "session_changed": touching}
        finally:
            job.segments = job.approved_text = None                # Transkript verwerfen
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

    def _verify(self, job: Job, ctx, ins, final: np.ndarray, tmp: Path) -> dict:
        """Misst in Pro Tools nach, ob das Ergebnis samplegenau sitzt: neue Spur zurücklesen und mit dem Ergebnis vergleichen.

        Nur bei neuer Spur (kein Fader, keine Inserts). Auf der Quellspur lässt sich der Export nicht mit dem Ergebnis vergleichen.
        """
        if not ins.created_track:
            return {"verified": None, "position_offset_samples": None}
        if job._cancel.is_set():                                   # Dienstende: nicht noch einmal Pro Tools bemühen
            job.warn("position_ungeprueft", "Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.")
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
                            job.warn("position_abweichung", f"Achtung: Das Ergebnis sitzt in Pro Tools {abs(off)} Samples zu "
                                     f"{'spät' if off > 0 else 'früh'}. Bitte prüfe die Stelle und melde das der Technik.")
                        return {"verified": off == 0, "position_offset_samples": off}
            job.warn("position_ungeprueft", "Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.")
        except Exception as ex:
            log.warning("Nachmessen gescheitert: %s", ex.code if isinstance(ex, errors.TiongError) else type(ex).__name__)
            job.warn("position_ungeprueft", "Tiong konnte nicht nachmessen, ob das Ergebnis samplegenau sitzt. Bitte höre die Stelle gegen.")
        return {"verified": False, "position_offset_samples": None}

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
            raise errors.TiongError("umwandlung_fehlgeschlagen", "Die Umwandlung hat nicht die ganze markierte Stelle geliefert. Es wurde "
                                  "nichts eingesetzt, die Session wurde nicht verändert. Bitte versuche es erneut.", 500)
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
        job.segments = self.asr.transcribe(audio.resample(mono, ctx.sample_rate, self.asr.sample_rate), self._progress(job, 0.06, 0.3), job._cancel.is_set)
        job.timings["erkennung"] = time.perf_counter() - t
        if not job.segments:
            raise errors.TiongError("keine_sprache_erkannt", "Im markierten Bereich wurde keine Sprache erkannt. Die Session wurde nicht "
                                  "verändert. Bitte prüfe die Markierung oder nimm Weg A.", 409)
        job.approval_deadline = time.time() + self.cfg.approval_timeout_s
        self._step(job, "freigabe", 0.4)
        while not job._approved.wait(min(1.0, max(0.01, job.approval_deadline - time.time()))):    # ohne Freigabe keine Synthese
            if time.time() < job.approval_deadline:
                continue
            raise errors.TiongError("freigabe_abgelaufen", f"Das Transkript wurde {int(self.cfg.approval_timeout_s // 60)} Minuten lang nicht "
                                  "freigegeben und zum Schutz der Quelle verworfen. Die Session wurde nicht verändert. Bitte starte den Auftrag neu.", 408)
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
            y = self.tts.synthesize(normalisiere(text, aussprache=pron), job.voice, prog, job._cancel.is_set,   # nur Text geht hinein
                                    style=dict(self.settings.data["speech"]))
            for code, wtext in getattr(self.tts, "last_warnings", []):
                job.warn(code, f"Abschnitt {i + 1}: {wtext}" if len(slots) > 1 else wtext)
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
                raise errors.TiongError("synthese_entgleist", f"Abschnitt {i + 1} wurde nicht sauber gesprochen: Die Ersatzstimme brauchte "
                                      f"{timing.sekunden(said)} statt etwa {timing.sekunden(b - a)}. Es wurde nichts eingesetzt, die Session "
                                      "wurde nicht verändert. Bitte versuche es erneut, nimm eine andere Stimme oder teile den Abschnitt "
                                      "im Transkript anders auf.", 500)
        log.debug("Job %s: Länge %s", job.id, job.approve_opts.get("timing"))
        if job.approve_opts.get("timing") == "natuerlich":
            y = timing.natural(pieces, ctx.sample_rate, ctx.frames)
            dev = (len(y) - ctx.frames) / ctx.sample_rate
            if abs(dev) >= 0.05:
                job.warn("laenge_weicht_ab", f"Die neue Fassung ist {timing.sekunden(dev)} {'länger' if dev > 0 else 'kürzer'} als die markierte Stelle "
                         "(natürliche Sprechlänge).")
            return audio.match_level(y, mono)
        al = timing.align(pieces, ctx.sample_rate, ctx.frames)       # Tempo wie im Original, jeder Satz möglichst unter seinem Original
        log.debug("Job %s: Tempo %.3f, Faktoren %s, Versatz %s s, Schlussstauchung %.3f", job.id, al.tempo, al.factors, al.offsets, al.squeeze)
        if not self.cfg.stretch_min - 1e-6 <= al.tempo * al.squeeze <= self.cfg.stretch_max + 1e-6:
            f = al.tempo * al.squeeze
            pct = round(abs(1 / f - 1) * 100)
            job.warn("tempo_stark_veraendert", f"Damit die neue Fassung im Tempo des Originals spricht und genau so lang ist wie die markierte Stelle, "
                     f"spricht die Ersatzstimme {pct} Prozent {'schneller' if f < 1 else 'langsamer'} als von Natur aus. Das kann hörbar sein."
                     + (" Kürze bei Bedarf den Text." if f < 1 else ""))
        late = max(al.offsets, default=0.0)
        if late >= 2.0:                                             # leichter Versatz ist gewollt erlaubt
            job.warn("versatz", f"Ein Satz beginnt bis zu {timing.sekunden(late)} später als im Original, weil die Sätze davor länger sind. "
                     "Kürze bei Bedarf den Text davor.")
        y = al.audio
        return audio.match_level(y, mono)                          # nur die Lautstärke orientiert sich an der Quelle
