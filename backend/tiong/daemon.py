"""Startet den lokalen Tiong-Dienst: Kernel-Sandbox (nur Loopback), niedrige Priorität, Eltern-Wächter, API auf 127.0.0.1.

Beenden – ob durch Signal, durch das Ende der App oder regulär – läuft immer über _cleanup(): Erkennungsprozess
beenden, Transkript verwerfen, Temp-Ordner leeren. Nur gegen SIGKILL und Stromausfall hilft das nicht; dafür liegt
während eines Auftrags nichts Schutzbedürftiges auf der Platte (jobs.py), und Start wie App räumen den Ordner erneut.
"""
from __future__ import annotations
import json, logging, os, platform, signal, socket, sys, threading, time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from . import netguard, debuglog
from .config import Config

log = logging.getLogger("tiong")
_cleanup_once = threading.Lock()
_cleaned = False


def build(cfg: Config):
    from .api import create_app
    from .engines.chatterbox import Chatterbox, SR
    from .engines.worker import WorkerEngine
    from .engines.whisper_cpp import WhisperCpp
    from .protools import ProTools
    model_dir = cfg.models_dir / "chatterbox-ml"
    # Gerechnet wird in einem eigenen Prozess; hier im Dienst wird kein Modell geladen.
    cb = WorkerEngine("tiong.engines.chatterbox:Chatterbox", {"model_dir": model_dir, "threads": cfg.threads}, SR, cfg.nice,
                      files_ok=Chatterbox(model_dir).available)
    cb.separation_ok = lambda: cb.available() and Chatterbox(model_dir).separator.available()     # Trennmodell fürs Freistellen
    cb.denoise_ok = lambda: cb.separation_ok() and Chatterbox(model_dir).denoiser.available()     # Editor: Rauschminderung
    asr = WhisperCpp(Path(os.environ.get("TIONG_WHISPER_BIN", cfg.support_dir / "bin" / "whisper-cli")),
                     Path(os.environ.get("TIONG_WHISPER_MODEL", cfg.models_dir / "whisper" / "ggml-large-v3-turbo.bin")), threads=cfg.threads)
    return create_app(cfg, ProTools(), cb, asr, cb)


def _cleanup(cfg: Config, app):
    """Läuft genau einmal. Wer zu spät kommt (Eltern-Wächter, zweites Signal), wartet, bis es fertig ist – sonst beendete
    er den Prozess, während das erste Aufräumen noch auf ein laufendes Einsetzen in Pro Tools wartet."""
    global _cleaned
    with _cleanup_once:
        if _cleaned:
            return
        from .engines import whisper_cpp, worker
        app.state.jobs.shutdown()                       # erst die Abbruch-Marke (und ein laufendes Einsetzen abwarten) …
        whisper_cpp.kill_all(); worker.kill_all()       # … dann die Rechenprozesse, damit kein Auftrag in der Lücke einen neuen startet
        try:                                            # nur die eigenen Dateien: Ein inzwischen neu gestarteter Dienst behält seine
            mine = json.loads(cfg.endpoint_file.read_text()).get("pid") == os.getpid()
        except (OSError, ValueError, AttributeError):
            mine = False
        if mine:
            for f in (cfg.endpoint_file, cfg.support_dir / "api-token", cfg.support_dir / "mcp-token"):
                f.unlink(missing_ok=True)
        _cleaned = True


def _watch_parent(pid: int, cfg: Config, app):
    """Beendet den Dienst, wenn die App verschwindet – kein Hintergrundprozess bleibt hängen, nichts bleibt liegen."""
    while True:
        time.sleep(1.0)
        try:
            os.kill(pid, 0)
            gone = os.getppid() == 1 and pid != 1
        except OSError:
            gone = True
        if gone:
            _cleanup(cfg, app)
            os._exit(0)


def _already_running(cfg: Config) -> bool:
    try:
        ep = json.loads(cfg.endpoint_file.read_text())
        os.kill(int(ep["pid"]), 0)
        with socket.socket() as s:
            s.settimeout(1.0)
            return s.connect_ex((cfg.host, int(ep["port"]))) == 0
    except (OSError, ValueError, KeyError):
        return False


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))    # kein Speicherabbild mit O-Ton oder Wortlaut; gilt auch für alle Kindprozesse
    except (ImportError, ValueError, OSError):
        pass
    netguard.enter_sandbox(["-m", "tiong.daemon"])        # kehrt nur zurück, wenn der Prozess in der Loopback-Sandbox läuft
    os.umask(0o077)                                     # alles, was Tiong anlegt, ist nur für den eigenen Benutzer lesbar
    cfg = Config()
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(cfg.log_dir / "backend.log", maxBytes=2_000_000, backupCount=3), logging.StreamHandler()])
    for h in logging.getLogger().handlers:
        h.setLevel(logging.INFO)                        # Einzelheiten nur ins Debugprotokoll
    debuglog.install(cfg.log_dir)
    netguard.install()                                  # Meldeebene im Python-Prozess
    if not netguard.sandboxed():
        log.error("Die Netzsperre des Systems ist nicht aktiv oder lässt Verbindungen nach außen zu. Tiong startet nicht."); sys.exit(4)
    try: os.nice(cfg.nice)
    except OSError: pass
    if _already_running(cfg):
        log.error("Es läuft bereits ein Tiong-Dienst."); sys.exit(3)
    sock = socket.socket()
    try:
        sock.bind((cfg.host, cfg.port))
    except OSError:
        log.error("Port %s ist belegt.", cfg.port); sys.exit(3)
    port = sock.getsockname()[1]
    # Erst die Endpunkt-Datei, dann (in build) das Token: So hält kein endender älterer Dienst das neue Token für seines.
    cfg.support_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(cfg.endpoint_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"host": cfg.host, "port": port, "pid": os.getpid()}, f)
    app = build(cfg)
    parent = int(os.environ.get("TIONG_PARENT_PID", "0"))
    if parent:
        threading.Thread(target=_watch_parent, args=(parent, cfg, app), daemon=True).start()
    # uvicorn gibt SIGTERM/SIGINT nach dem geordneten Herunterfahren an das System zurück; ein finally hier liefe dann nicht mehr.
    # Deshalb hängt das Aufräumen am Shutdown-Ereignis der Anwendung.
    app.router.on_shutdown.append(lambda: _cleanup(cfg, app))
    signal.signal(signal.SIGHUP, lambda *_: (_cleanup(cfg, app), os._exit(0)))
    import uvicorn
    log.info("Tiong-Dienst startet auf %s:%s (%s, %s Threads, Sandbox aktiv)", cfg.host, port, platform.machine(), cfg.threads)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, timeout_graceful_shutdown=2))
    try:
        server.run(sockets=[sock])                      # SIGTERM und SIGINT beendet uvicorn geordnet; danach wird aufgeräumt
    finally:
        _cleanup(cfg, app)


if __name__ == "__main__":
    main()
