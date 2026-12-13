"""Rechenwerk in einem eigenen Prozess.

Warum: Das Laden der Modelle und das Rechnen blockieren sonst den Dienst (die API antwortete bis zu 30 s nicht).
Im eigenen Prozess bleibt die API immer ansprechbar, und ein Abbruch ist hart: Der Prozess wird beendet, statt
auf die nächste Abbruchstelle im Modell zu warten.

Der Kindprozess erbt die Sandbox des Dienstes (nur Loopback). Er bekommt Audio und Text über eine Pipe und
schreibt nichts auf die Platte. Endet der Dienst, endet er auch: Die Pipe reißt ab, und ein Wächter prüft den
Elternprozess. Protokollzeilen und blockierte Verbindungsversuche des Kindes gehen über die Pipe an den Dienst.
Nach zehn Minuten ohne Auftrag endet der Prozess und gibt seinen Speicher (bis 2 GB) frei.
"""
from __future__ import annotations
import importlib, logging, multiprocessing, os, threading, time, traceback
from .. import errors, i18n, netguard
from ..i18n import T

log = logging.getLogger("tiong.worker")
IDLE_S = 600.0
_live: set = set()
_live_lock = threading.Lock()
_ctx = multiprocessing.get_context("spawn")            # kein fork: gRPC und ONNX Runtime vertragen das nicht


def kill_all() -> None:
    """Beendet alle Rechenprozesse sofort. Für das Beenden des Dienstes."""
    with _live_lock:
        procs = list(_live)
    for p in procs:
        if p.is_alive():
            p.kill()


def _watch_parent(ppid: int):
    while True:
        time.sleep(1.0)
        if os.getppid() != ppid:
            os._exit(0)


def _where(ex: BaseException) -> str:
    """Fehlerart und Fundstellen, aber nie der Text der Ausnahme: Der könnte Inhalte tragen."""
    frames = traceback.extract_tb(ex.__traceback__)[-6:]
    return type(ex).__name__ + " bei " + " < ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in reversed(frames))


class _PipeLog(logging.Handler):
    def __init__(self, send):
        super().__init__(logging.INFO); self._send = send
    def emit(self, record):
        try: self._send(("log", (record.levelno, record.name, record.getMessage())))
        except Exception: pass


def _serve(conn, factory: str, kwargs: dict, nice: int):
    """Läuft im Kindprozess: baut das Rechenwerk und beantwortet Aufträge, bis die Pipe schließt."""
    threading.Thread(target=_watch_parent, args=(os.getppid(),), daemon=True).start()
    lock = threading.Lock()

    def send(msg):
        with lock:
            conn.send(msg)
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))       # kein Speicherabbild mit O-Ton auf der Platte
    except (ImportError, ValueError, OSError):
        pass
    try: os.nice(nice)
    except OSError: pass
    netguard.on_violation = lambda entry: send(("violation", entry))
    netguard.install()                                         # Meldeebene auch hier, wo gerechnet wird
    logging.basicConfig(level=logging.INFO, handlers=[_PipeLog(send)], force=True)
    try:
        module, name = factory.split(":")
        engine = getattr(importlib.import_module(module), name)(**kwargs)
    except BaseException as ex:
        send(("init_error", _where(ex)))
        return
    send(("ready", None))                                      # erst jetzt schickt der Dienst den O-Ton herüber
    while True:
        try:
            method, args = conn.recv()
        except (EOFError, OSError):
            return
        try:
            if method == "analyze":
                send(("result", engine.analyze(args[0], lambda p: send(("progress", float(p))), lambda: False)))
            elif method in ("convert", "synthesize"):
                *pos, kw = args                                          # letzter Eintrag: Schlüsselwortargumente
                i18n.set_language(kw.pop("ui_language", "de"))          # Meldungen in der Sprache der Oberfläche
                out = getattr(engine, method)(*pos, lambda p: send(("progress", float(p))), lambda: False, **kw)
                send(("result", (out, list(getattr(engine, "last_warnings", [])))))
            else:
                send(("result", getattr(engine, method)(*args)))
        except errors.TiongError as ex:
            send(("error", (ex.code, ex.message, ex.status)))
        except Exception as ex:                          # der Text der Ausnahme bleibt im Kindprozess
            send(("crash", _where(ex)))


class WorkerEngine:
    """Stellvertreter im Dienst: gleiche Schnittstelle wie das Rechenwerk, gerechnet wird im Kindprozess."""

    def __init__(self, factory: str, kwargs: dict, sample_rate: int, nice: int = 10, files_ok=None, idle_s: float = IDLE_S):
        self.factory, self.kwargs, self.sample_rate, self.nice, self.idle_s = factory, kwargs, sample_rate, nice, idle_s
        self._files_ok = files_ok
        self._proc = self._conn = self._idle = None
        self._ready = False
        self._lock = threading.Lock()                   # ein Auftrag zur Zeit
        self.last_warnings: list = []

    def available(self) -> bool:
        return bool(self._files_ok()) if self._files_ok else True

    def _start(self):
        if self._proc is None or not self._proc.is_alive():
            self._conn, child = _ctx.Pipe()
            self._proc = _ctx.Process(target=_serve, args=(child, self.factory, self.kwargs, self.nice), name="tiong-rechenwerk", daemon=True)
            self._proc.start()
            child.close()
            self._ready = False
            with _live_lock:
                _live.add(self._proc)
            log.info("Rechenprozess gestartet")

    def stop(self):
        p, self._proc, c, self._conn = self._proc, None, self._conn, None
        if p is not None:
            if p.is_alive():
                p.kill()
            p.join(5)
            with _live_lock:
                _live.discard(p)
        if c is not None:
            c.close()
        return p.exitcode if p is not None else None

    def _stop_if_idle(self):
        if self._lock.acquire(blocking=False):          # läuft gerade ein Auftrag, bleibt der Prozess
            try:
                if self._proc is not None:
                    self.stop(); log.info("Rechenprozess nach Leerlauf beendet")
            finally:
                self._lock.release()

    def _call(self, method: str, args: tuple, progress=None, cancelled=None, limit_s: float = 600.0):
        with self._lock:
            if self._idle is not None:
                self._idle.cancel()
            self._start()
            deadline = time.monotonic() + limit_s
            try:
                if self._ready:
                    self._conn.send((method, args))
                while True:
                    if cancelled and cancelled():
                        self.stop()                      # harter Abbruch: Prozess weg, der nächste Auftrag startet einen neuen
                        raise errors.cancelled()
                    if time.monotonic() > deadline:      # ein hängendes Rechenwerk blockiert Tiong nicht ewig
                        self.stop()
                        log.error("Rechenwerk: keine Antwort nach %.0f s (%s)", limit_s, method)
                        raise errors.TiongError("rechenwerk_haengt", T("Die Verarbeitung hat zu lange gedauert und wurde beendet. Die Session "
                                                "wurde nicht verändert. Bitte versuche es mit einem kürzeren Abschnitt erneut.",
                                                "Processing took too long and was stopped. The session was not changed. Please try again "
                                                "with a shorter section."), 504)
                    if not self._conn.poll(0.1):
                        if not self._proc.is_alive():
                            raise EOFError
                        continue
                    kind, payload = self._conn.recv()
                    if kind == "ready":                  # Rechenwerk steht und liest: Jetzt kann das Senden nicht mehr hängen
                        self._ready = True
                        self._conn.send((method, args))
                    elif kind == "progress":
                        if progress: progress(payload)
                    elif kind == "log":
                        logging.getLogger(payload[1]).log(payload[0], "%s", payload[2])
                    elif kind == "violation":
                        netguard.record(payload)
                    elif kind == "result":
                        return payload
                    elif kind == "error":
                        raise errors.TiongError(*payload)
                    elif kind == "init_error":
                        self.stop()
                        log.error("Rechenwerk lässt sich nicht aufbauen: %s", payload)
                        raise errors.TiongError("rechenwerk_startet_nicht", T("Die Verarbeitung lässt sich nicht starten: Ein Teil von Tiong fehlt "
                                                "oder ist beschädigt. Die Session wurde nicht verändert. Bitte wende dich an die Technik; "
                                                "Einzelheiten stehen im Protokoll.",
                                                "Processing cannot start: a part of Tiong is missing or damaged. The session was not changed. "
                                                "Please contact your technical support; details are in the log."), 500)
                    else:
                        log.error("Rechenwerk: %s (%s)", payload, method)
                        raise errors.TiongError("rechenwerk_fehler", T("Die Verarbeitung ist fehlgeschlagen. Die Session wurde nicht "
                                                "verändert. Bitte versuche es erneut; Einzelheiten stehen im Protokoll.",
                                                "Processing failed. The session was not changed. Please try again; details are in the log."), 500)
            except (EOFError, OSError, BrokenPipeError):
                code = self.stop()
                log.error("Rechenprozess unerwartet beendet (%s, Exit-Code %s)", method, code)
                if code == -9:                           # vom System beendet: fast immer Speichermangel
                    raise errors.TiongError("rechenwerk_beendet", T("Die Verarbeitung wurde vom System beendet, vermutlich wegen zu wenig "
                                            "Arbeitsspeicher. Die Session wurde nicht verändert. Bitte versuche es mit einem kürzeren Abschnitt erneut.",
                                            "Processing was stopped by the system, probably because of too little memory. The session was not "
                                            "changed. Please try again with a shorter section."), 500)
                raise errors.TiongError("rechenwerk_beendet", T("Die Verarbeitung wurde unerwartet beendet. Die Session wurde nicht verändert. "
                                        "Bitte versuche es erneut; bleibt der Fehler, wende dich an die Technik.",
                                        "Processing ended unexpectedly. The session was not changed. Please try again; if the error persists, "
                                        "contact your technical support."), 500)
            finally:
                if self.idle_s > 0 and self._proc is not None:
                    self._idle = threading.Timer(self.idle_s, self._stop_if_idle)
                    self._idle.daemon = True
                    self._idle.start()

    # Zeitlimits: großzügig über dem, was ein langsamer Intel-Rechner braucht – sie fangen Hänger, nicht langsame Läufe.
    def speaker_similarity(self, mono, voice, cancelled=None) -> float:
        return self._call("speaker_similarity", (mono, voice), None, cancelled, 300.0)

    def analyze(self, mono16, progress, cancelled) -> dict:
        return self._call("analyze", (mono16,), progress, cancelled, 600.0 + 60.0 * len(mono16) / 16000)

    def embed(self, mono16):
        return self._call("embed", (mono16,), None, None, 300.0)

    def denoise(self, mono48):
        return self._call("denoise", (mono48,), None, None, 300.0 + 2.0 * len(mono48) / 48000)

    def convert(self, mono, voice, progress, cancelled):
        out, self.last_warnings = self._call("convert", (mono, voice, {"ui_language": i18n.language()}), progress, cancelled, 600.0 + 60.0 * len(mono) / self.sample_rate)
        return out

    def synthesize(self, text, voice, progress, cancelled, style=None, language="de"):
        out, self.last_warnings = self._call("synthesize", (text, voice, {"style": style, "language": language, "ui_language": i18n.language()}), progress, cancelled, 600.0 + 3.0 * len(text))
        return out
