"""Netzsperre: Im Betrieb darf Tiong nur mit dem eigenen Rechner sprechen.

Zwei Ebenen:
1. Erzwungen wird die Sperre vom Betriebssystem: Der ganze Dienst läuft in einer macOS-Sandbox, die nur
   Verbindungen zum eigenen Rechner erlaubt (Profil in loopback.sb). Das gilt für jeden Code im Prozess, auch für
   nativen (gRPC, ONNX Runtime), und vererbt sich auf alle Kindprozesse. Ohne diese Sandbox startet der Dienst nicht.
2. Im Python-Prozess werden Verbindungsaufbau und Namensauflösung zusätzlich abgefangen. Das ist die Meldeebene:
   Versuche werden protokolliert und als Verstoß gezeigt (/v1/status). Sie allein wäre keine Sperre.

Zusätzlich setzen wir die Offline-Schalter bekannter Bibliotheken, damit sie es gar nicht erst versuchen.
"""
from __future__ import annotations
from pathlib import Path
import ctypes, ipaddress, logging, os, socket, sys, threading, time

log = logging.getLogger("tiong.netguard")
OFFLINE_ENV = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
               "DO_NOT_TRACK": "1", "PIP_NO_INDEX": "1", "GRADIO_ANALYTICS_ENABLED": "False", "NO_PROXY": "localhost,127.0.0.1,::1",
               "ORT_DISABLE_TELEMETRY": "1"}
SANDBOX_EXEC = "/usr/bin/sandbox-exec"                      # fester Pfad, nie über PATH
NO_NETWORK_PROFILE = "(version 1)(allow default)(deny network*)"
PROFILE_FILE = Path(__file__).with_name("loopback.sb")     # das eine Profil für Dienst und App
PTSL_PORT = 31416


def sandbox_argv(api_port: int, home: str | None = None) -> list[str]:
    """Befehlspräfix für die Loopback-Sandbox: nur IPv4-TCP zum eigenen Rechner, nur zur API und zu Pro Tools."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    return [SANDBOX_EXEC, "-D", f"HOME={home}", "-D", f"API_PORT={int(api_port)}", "-f", str(PROFILE_FILE)]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
_LOCAL_NAMES = {"localhost", "localhost.", ""}
_violations: list[dict] = []
_lock = threading.Lock()
_orig: dict = {}
on_violation = None          # im Rechenprozess gesetzt (engines/worker.py)


class NetworkBlocked(PermissionError):
    """Tiong hat eine nicht-lokale Verbindung verhindert."""


def is_local(host) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip("[]")
    if host.lower() in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def record(entry: dict) -> None:
    """Merkt einen blockierten Verbindungsversuch – einen eigenen oder einen, den ein Rechenprozess gemeldet hat."""
    with _lock:
        _violations.append(entry)
        del _violations[:-200]
    log.error("NETZSPERRE: %s nach %s blockiert", entry.get("kind"), entry.get("target"))


def _violation(kind: str, target: str):
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "target": target}
    if on_violation:                                   # im Rechenprozess: an den Dienst melden
        try: on_violation(entry)
        except Exception: pass
    else:
        record(entry)
    raise NetworkBlocked(f"Tiong hat eine Netzwerkverbindung nach außen blockiert ({kind}: {target}).")


def _check_addr(sock, address, kind):
    if sock.family == getattr(socket, "AF_UNIX", object()):
        return
    host = address[0] if isinstance(address, tuple) else address
    if not is_local(host):
        _violation(kind, str(host))


def install() -> None:
    """Aktiviert die Sperre für diesen Prozess. Mehrfacher Aufruf ist unschädlich."""
    os.environ.update(OFFLINE_ENV)
    # Vor dem ersten „import grpc“: Ohne das kann sich gRPC mit dem Start von Kindprozessen (whisper.cpp) verklemmen
    # und sucht Namen über einen eigenen Resolver.
    os.environ.update(GRPC_ENABLE_FORK_SUPPORT="false", GRPC_DNS_RESOLVER="native")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)
    if _orig:
        return
    S = socket.socket
    _orig.update(connect=S.connect, connect_ex=S.connect_ex, sendto=S.sendto, getaddrinfo=socket.getaddrinfo,
                 gethostbyname=socket.gethostbyname, gethostbyname_ex=socket.gethostbyname_ex, sendmsg=S.sendmsg)

    def connect(self, address): _check_addr(self, address, "connect"); return _orig["connect"](self, address)
    def connect_ex(self, address): _check_addr(self, address, "connect"); return _orig["connect_ex"](self, address)
    def sendto(self, data, *args):
        _check_addr(self, args[-1], "sendto"); return _orig["sendto"](self, data, *args)
    def getaddrinfo(host, *a, **k):
        if not is_local(host): _violation("DNS", str(host))
        return _orig["getaddrinfo"](host, *a, **k)
    def gethostbyname(host):
        if not is_local(host): _violation("DNS", str(host))
        return _orig["gethostbyname"](host)
    def gethostbyname_ex(host):
        if not is_local(host): _violation("DNS", str(host))
        return _orig["gethostbyname_ex"](host)
    def sendmsg(self, buffers, ancdata=(), flags=0, address=None):
        if address is not None: _check_addr(self, address, "sendmsg")
        return _orig["sendmsg"](self, buffers, ancdata, flags, address)
    S.connect, S.connect_ex, S.sendto, S.sendmsg = connect, connect_ex, sendto, sendmsg
    socket.getaddrinfo, socket.gethostbyname, socket.gethostbyname_ex = getaddrinfo, gethostbyname, gethostbyname_ex


def uninstall() -> None:
    """Nur für Tests."""
    if not _orig:
        return
    S = socket.socket
    S.connect, S.connect_ex, S.sendto, S.sendmsg = _orig["connect"], _orig["connect_ex"], _orig["sendto"], _orig["sendmsg"]
    socket.getaddrinfo, socket.gethostbyname, socket.gethostbyname_ex = _orig["getaddrinfo"], _orig["gethostbyname"], _orig["gethostbyname_ex"]
    _orig.clear()


def installed() -> bool:
    return bool(_orig)


def violations() -> list[dict]:
    with _lock:
        return list(_violations)


def clear_violations() -> None:
    with _lock:
        _violations.clear()


def in_sandbox() -> bool:
    """Fragt den Kernel, ob dieser Prozess in irgendeiner Sandbox läuft (nicht fälschbar über Umgebungsvariablen)."""
    try:
        return ctypes.CDLL("/usr/lib/libSystem.dylib").sandbox_check(os.getpid(), None, 0) == 1
    except (OSError, AttributeError):
        return False


def _refused(family, kind, address) -> bool:
    s = socket.socket(family, kind)
    s.settimeout(0.5)
    try:
        _orig.get("connect", socket.socket.connect)(s, address)
        return False
    except PermissionError:
        return True
    except OSError:                                    # etwa „kein Netz“ oder „niemand lauscht“: der Kernel hätte es zugelassen
        return False
    finally:
        s.close()


def network_blocked() -> bool:
    """Probiert es aus, statt zu fragen: Verbindungsversuche müssen schon am Kernel scheitern.

    Geprüft wird UDP nach außen (Dokumentationsadresse 192.0.2.1, RFC 5737), UDP und TCP über IPv6 zum eigenen Rechner
    und UDP an fe80::1 auf jeder Netzwerkschnittstelle. Nichts davon sendet ein Paket: Ein UDP-„connect“ sendet nie,
    und der TCP-Versuch geht an den eigenen Rechner.
    """
    probes = [(socket.AF_INET, socket.SOCK_DGRAM, ("192.0.2.1", 9)), (socket.AF_INET, socket.SOCK_DGRAM, ("127.0.0.1", 9)),
              (socket.AF_INET6, socket.SOCK_DGRAM, ("::1", 9, 0, 0)), (socket.AF_INET6, socket.SOCK_STREAM, ("::1", 9, 0, 0))]
    try:
        probes += [(socket.AF_INET6, socket.SOCK_DGRAM, ("fe80::1", 9, 0, i)) for i, n in socket.if_nameindex() if not n.startswith("lo")]
    except OSError:
        pass
    return all(_refused(*p) for p in probes) and _listen_refused()


def _listen_refused() -> bool:
    """Ein Port im Netz darf sich nicht öffnen lassen: bind auf alle Schnittstellen (beliebiger Port) muss am Kernel scheitern."""
    try:
        with socket.socket() as s:
            s.bind(("0.0.0.0", 0))
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def sandboxed() -> bool:
    """Wahr nur, wenn die Sandbox aktiv ist UND wirklich nichts nach außen geht – eine fremde, offene Sandbox zählt nicht."""
    return in_sandbox() and network_blocked()


def enter_sandbox(argv: list[str]) -> None:
    """Startet diesen Prozess in der Loopback-Sandbox neu. Kehrt nur zurück, wenn er schon in einer Sandbox läuft.

    Der Port der API wird vorher festgelegt, weil die Sandbox nur ihn und Pro Tools erlaubt. Startet die App den Dienst,
    läuft er schon in ihrer Sandbox und bekommt den Port von ihr (TIONG_PORT).
    """
    if in_sandbox():                                   # Schachteln geht nicht; ob die vorhandene Sandbox dicht ist, prüft der Aufrufer
        return
    if not os.path.exists(SANDBOX_EXEC):
        raise RuntimeError("sandbox-exec fehlt – die Netzsperre lässt sich nicht erzwingen. Tiong startet nicht.")
    port = int(os.environ.get("TIONG_PORT") or 0) or free_port()
    os.environ["TIONG_PORT"] = str(port)
    os.execv(SANDBOX_EXEC, sandbox_argv(port) + [sys.executable, *argv])


def sandbox_prefix() -> list[str]:
    """Befehlspräfix für Kindprozesse. In der Sandbox des Dienstes erbt das Kind die Sperre (Schachteln geht nicht);
    außerhalb, etwa in Tests, startet es in einer eigenen Sandbox ganz ohne Netz."""
    if in_sandbox():
        return []
    if not os.path.exists(SANDBOX_EXEC):
        raise RuntimeError("sandbox-exec fehlt – Kindprozesse können nicht vom Netz getrennt werden.")
    return [SANDBOX_EXEC, "-p", NO_NETWORK_PROFILE]


def child_env() -> dict:
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(OFFLINE_ENV)
    return env
