"""Lokale HTTP-API von Tiong (API first): Oberfläche, MCP-Server und Tests benutzen genau diese Schnittstelle.

Sicherheit: lauscht nur auf 127.0.0.1, verlangt ein Zugangstoken und weist Anfragen aus Webseiten (Origin-Header)
und mit fremdem Host-Header ab. Das Token wird bei jedem Start neu erzeugt (Datei mit Rechten 600).

Zwei Rollen: Die App hat das Token „api-token“ und darf alles. Der MCP-Server bekommt ein eigenes Token „mcp-token“.
Damit geht nur etwas, solange MCP eingeschaltet ist, und nur, was in der Erlaubnisliste steht. Wortlaut (Transkript lesen,
ändern, freigeben; Aussprache-Wörterbuch) und Namen aus der Session gibt es nur in der Stufe „Inhalte“; jede solche
Herausgabe wird protokolliert. Den MCP-Schalter selbst kann diese Rolle nie umlegen.
"""
from __future__ import annotations
import re
import asyncio, json, os, platform, secrets
from pathlib import Path
from typing import Literal, Optional
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from . import __version__, errors, netguard, voices
from .config import Config
from .jobs import JobManager, PROTECTION
from .settings import APPEARANCES, Settings


class JobRequest(BaseModel):
    mode: Literal["a", "b"]
    voice: str
    placement: Literal["new_track", "replace"] = "new_track"


class TranscriptUpdate(BaseModel):
    segments: list[str] = Field(max_length=2000)


class Approval(BaseModel):
    """Weg B: „cliplaenge“ hält die Länge der markierten Stelle samplegenau (satzweise eingesetzt), „natuerlich“ dehnt nichts."""
    timing: Literal["cliplaenge", "natuerlich"] = "cliplaenge"


class McpUpdate(BaseModel):
    enabled: bool
    level: Literal["steuerung", "inhalte"] = "steuerung"
    warning_acknowledged: bool = False
    content_warning_acknowledged: bool = False


class AppearanceUpdate(BaseModel):
    appearance: str


class PronunciationUpdate(BaseModel):
    entries: dict[str, str]


class SpeechUpdate(BaseModel):
    lebendigkeit: float = Field(ge=0.0, le=1.0)
    ausdruck: float = Field(ge=0.0, le=1.0)


class FavoritesUpdate(BaseModel):
    voices: list[str] = Field(max_length=200)


def new_token(cfg: Config, name: str = "api-token") -> str:
    """Erzeugt bei jedem Start ein frisches Token und legt es atomar mit Rechten 600 ab. Nie leer."""
    token = secrets.token_urlsafe(32)
    path = cfg.support_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".neu")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    os.replace(tmp, path)
    return token


def _err(code: str, message: str, status: int, **extra) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "severity": "fehler", "message": message, **extra}}, status_code=status)


# Was ein über MCP verbundenes Programm darf, steht hier vollständig – alles andere ist gesperrt (Erlaubnisliste).
# Stufe „Steuerung“: bedienen und Zustand lesen, ohne Wortlaut und ohne Namen aus der Session.
# Stufe „Inhalte“: zusätzlich Transkript lesen, ändern und freigeben, Aussprache-Wörterbuch, Namen von Session und Spuren.
_MCP_CONTROL = re.compile(r"(GET /v1/(status|protools/context|voices|voices/[^/]+/preview|modes|docs|docs/[^/]+|settings/mcp|settings/appearance|settings/favorites|settings/speech|jobs/[^/]+|jobs/[^/]+/events)"
                          r"|POST /v1/(jobs|jobs/[^/]+/cancel))")
_MCP_CONTENT = re.compile(r"((GET|PUT) /v1/(jobs/[^/]+/transcript|settings/pronunciation)|POST /v1/jobs/[^/]+/approve)")
DOCS_DIR = Path(__file__).parent / "docs"
DOCS = {"handbuch": "Handbuch", "lizenzen": "Lizenzen", "lizenztexte": "Lizenztexte im Wortlaut"}
_NAME_KEYS = {"session_name", "track_name", "track", "session"}
_NAME_LISTS = {"candidates"}                             # Listen von Spurnamen: Anzahl bleibt sichtbar, Namen nicht
HIDDEN = "(Name verborgen)"


def _hide(data, names):
    """Für die MCP-Stufe „Steuerung“: Namen von Session, Spuren und Clips entfernen – in Feldern und in Texten."""
    if isinstance(data, dict):
        return {k: (None if k in _NAME_KEYS and isinstance(v, str) else
                    [HIDDEN] * len(v) if k in _NAME_LISTS and isinstance(v, list) else _hide(v, names)) for k, v in data.items()}
    if isinstance(data, list):
        return [_hide(v, names) for v in data]
    if isinstance(data, str):
        for n in names:                                  # Tiong setzt Namen in Texten immer in „…“; Clips beginnen mit dem Spurnamen
            data = re.sub("„" + re.escape(n) + "[^“]*“", "„" + HIDDEN + "“", data)
    return data


def create_app(cfg: Config, protools, converter, recognizer, synthesizer, token: Optional[str] = None, mcp_token: Optional[str] = None,
               extra_hosts: tuple = ()) -> FastAPI:
    settings = Settings(cfg.settings_file, cfg.audit_log)
    jobs = JobManager(cfg, protools, converter, recognizer, synthesizer, settings)
    token = (token or new_token(cfg)).encode()
    mcp_token = (mcp_token or new_token(cfg, "mcp-token")).encode()
    if len(token) < 16 or len(mcp_token) < 16 or token == mcp_token:
        raise ValueError("Zugangstoken zu kurz oder nicht eindeutig")
    hosts = {"127.0.0.1", "localhost", *extra_hosts}
    app = FastAPI(title="Tiong – lokale API", version=__version__,
                  description="Lokale O-Ton-Verfremdung für Pro Tools. Alle Endpunkte liegen unter /v1 und sind nur von diesem Rechner erreichbar.")
    app.state.jobs, app.state.settings, app.state.cfg = jobs, settings, cfg

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in hosts or request.headers.get("origin"):
            return _err("abgelehnt", "Anfrage abgelehnt.", 403)
        got = request.headers.get("x-tiong-token", "").encode("utf-8", "replace")
        if got and secrets.compare_digest(got, token):
            return await call_next(request)
        if got and secrets.compare_digest(got, mcp_token):
            path = request.url.path
            if not settings.data["mcp_enabled"]:
                return _err("mcp_aus", "Der MCP-Server ist ausgeschaltet. Er lässt sich nur in Tiong selbst einschalten.", 403)
            if path.startswith("/v1/settings/mcp") and request.method != "GET":
                return _err("nur_in_tiong", "Der MCP-Server lässt sich nur in Tiong selbst ein- und ausschalten.", 403)
            what = f"{request.method} {path.rstrip('/')}"
            if _MCP_CONTENT.fullmatch(what):
                if settings.data["mcp_level"] != "inhalte":
                    return _err("stufe_inhalte_noetig", "Transkript lesen, ändern und freigeben geht über den MCP-Server nur in der Stufe „Inhalte“. "
                                "Die Stufe lässt sich nur in Tiong selbst einschalten. Bitte gib das Transkript im Tiong-Fenster frei.", 403)
                settings.audit(f"MCP, Stufe Inhalte: {request.method} {'Aussprache-Wörterbuch' if 'pronunciation' in path else path.rsplit('/', 1)[-1]}")
            elif not _MCP_CONTROL.fullmatch(what):
                return _err("nicht_ueber_mcp", "Das geht über den MCP-Server nicht, nur in Tiong selbst.", 403)
            request.state.hide_names = settings.data["mcp_level"] != "inhalte"
            return await call_next(request)
        return _err("token_fehlt", "Zugangstoken fehlt oder ist falsch.", 401)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, ex: RequestValidationError):
        fields = sorted({str(e["loc"][-1]) for e in ex.errors() if e.get("loc")})
        return _err("eingabe_ungueltig", "Die Anfrage ist unvollständig oder enthält ungültige Werte"
                    + (": " + ", ".join(f"„{f}“" for f in fields) if fields else "") + ". Die erlaubten Werte stehen in der API-Beschreibung.", 422, fields=fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_, ex: StarletteHTTPException):
        if ex.status_code == 404:
            return _err("unbekannt", "Diese Adresse gibt es in der Tiong-API nicht.", 404)
        if ex.status_code == 405:
            return _err("methode_falsch", "Diese Adresse gibt es, aber nicht mit dieser Methode.", 405)
        return _err("anfrage_fehlgeschlagen", "Die Anfrage konnte nicht verarbeitet werden.", ex.status_code)

    def view(request: Request, data):
        """Antwort für die Rolle des Anfragenden: In der MCP-Stufe „Steuerung“ ohne Namen aus der Session."""
        if not getattr(request.state, "hide_names", False):
            return data
        j = jobs.current
        names = set(getattr(protools, "names", ())) | {(j.context or {}).get(k) for k in ("session_name", "track_name")} if j else set(getattr(protools, "names", ()))
        return _hide(data, sorted((n for n in names if n), key=len, reverse=True))

    @app.exception_handler(errors.TiongError)
    async def tiong_error(request: Request, ex: errors.TiongError):
        return JSONResponse(view(request, {"error": ex.public()}), status_code=ex.status)

    def avail(e) -> bool:
        return bool(getattr(e, "available", lambda: True)())

    def network() -> dict:
        v, sb = netguard.violations(), netguard.sandboxed()
        if v:
            code, sev, text = "verstoss", "fehler", f"Achtung: Tiong hat {len(v)} Verbindungsversuche nach außen blockiert. Bitte melde das der Technik."
        elif sb:
            code, sev, text = "gesperrt", "ok", "Netzsperre aktiv: Tiong kann nur mit diesem Rechner sprechen."
        else:
            code, sev, text = "ungesichert", "fehler", "Achtung: Die Netzsperre des Systems ist nicht aktiv."
        return {"code": code, "severity": sev, "state_text": text, "sandbox": sb, "guard_active": netguard.installed(), "violations": v}

    def pt_status() -> dict:
        st = protools.status()
        if not st.get("reachable"):
            code, sev, text = "nicht_erreichbar", "fehler", "Pro Tools ist nicht erreichbar. Bitte starte Pro Tools."
        elif st.get("busy"):
            code, sev, text = "beschaeftigt", "info", "Tiong arbeitet gerade mit Pro Tools."
        elif not st.get("supported", True):
            code, sev, text = "zu_alt", "fehler", "Diese Pro-Tools-Version ist zu alt. Tiong braucht Pro Tools 2026.4 oder neuer."
        elif not st.get("session"):
            code, sev, text = "keine_session", "warnung", "Pro Tools läuft, aber es ist keine Session geöffnet."
        else:
            code, sev, text = "bereit", "ok", "Pro Tools ist verbunden."
        return {**st, "code": code, "severity": sev, "state_text": text}

    @app.get("/v1/status", summary="Gesamtzustand für die Oberfläche")
    def status(request: Request):
        j = jobs.current
        m = settings.mcp()
        return view(request, {"version": __version__, "arch": platform.machine(), "protools": pt_status(),
                "engines": {"stimmumwandlung": avail(converter), "spracherkennung": avail(recognizer), "sprachsynthese": avail(synthesizer)},
                "network": network(), "mcp": {k: m[k] for k in ("enabled", "level", "state_text", "severity")},
                "appearance": settings.data["appearance"], "job": j.public() if j else None})

    @app.get("/v1/protools/context", summary="Markierte Spur und Selektion in Pro Tools")
    def context(request: Request):
        return view(request, protools.context().public())

    @app.get("/v1/voices", summary="Installierte Ersatzstimmen")
    def list_voices():
        fav = set(settings.data["favorite_voices"])
        return {"voices": [{**v.public(), "favorite": v.id in fav} for v in voices.list_voices(cfg.voices_dir)]}

    @app.get("/v1/voices/{voice_id}/preview", summary="Hörprobe einer Ersatzstimme (WAV)")
    def voice_preview(voice_id: str):
        return Response(voices.preview(cfg.voices_dir, voice_id), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.get("/v1/docs", summary="Handbuch und Lizenzen: Übersicht")
    def docs_list():
        return {"docs": [{"id": i, "title": t} for i, t in DOCS.items()]}

    @app.get("/v1/docs/{doc_id}", summary="Handbuch oder Lizenzen als Markdown-Text")
    def doc(doc_id: str):
        if doc_id not in DOCS:
            raise errors.TiongError("dokument_unbekannt", "Dieses Dokument gibt es nicht.", 404)
        return {"id": doc_id, "title": DOCS[doc_id], "markdown": (DOCS_DIR / f"{doc_id}.md").read_text(encoding="utf-8")}

    @app.get("/v1/modes", summary="Die beiden Verfremdungswege und was sie schützen")
    def modes():
        return {"a": {"name": "Stimmumwandlung", "timing": "bleibt samplegenau erhalten", **PROTECTION["a"]},
                "b": {"name": "Transkript und neue Sprachaufnahme", "timing": "wählbar: so lang wie die markierte Stelle oder natürliche Sprechlänge; jeder Satz beginnt an seiner Stelle", **PROTECTION["b"]}}

    @app.post("/v1/jobs", status_code=202, summary="Markierten Bereich verarbeiten")
    def start_job(request: Request, req: JobRequest):
        return view(request, jobs.start(req.mode, voices.get_voice(cfg.voices_dir, req.voice), req.placement).public())

    @app.get("/v1/jobs/{job_id}", summary="Zustand eines Auftrags")
    def get_job(request: Request, job_id: str):
        return view(request, jobs.get(job_id).public())

    @app.post("/v1/jobs/{job_id}/cancel", summary="Auftrag abbrechen")
    def cancel_job(request: Request, job_id: str):
        return view(request, jobs.cancel(job_id).public())

    @app.get("/v1/jobs/{job_id}/transcript", summary="Transkript lesen (nur während der Freigabe)")
    def get_transcript(job_id: str):
        return {"segments": jobs.transcript(job_id),
                "next_actions": ["Transkript ändern: PUT auf diese Adresse", f"Freigeben: POST /v1/jobs/{job_id}/approve", f"Abbrechen: POST /v1/jobs/{job_id}/cancel"]}

    @app.put("/v1/jobs/{job_id}/transcript", summary="Transkript korrigieren")
    def put_transcript(job_id: str, body: TranscriptUpdate):
        jobs.set_transcript(job_id, body.segments)
        return get_transcript(job_id)

    @app.post("/v1/jobs/{job_id}/approve", summary="Transkript freigeben und Synthese starten")
    def approve(job_id: str, body: Approval):
        return jobs.approve(job_id, body.timing).public()

    @app.get("/v1/jobs/{job_id}/events", summary="Fortschritt als Ereignisstrom (Server-Sent Events)")
    async def events(request: Request, job_id: str, after: int = 0):
        job = jobs.get(job_id)

        async def stream():
            seq = after
            while True:
                new = await asyncio.to_thread(job.wait_events, seq, 10.0)
                if not new:
                    yield ": ping\n\n"                              # Herzschlag für die Verbindung
                for ev in new:
                    seq = ev["seq"] + 1
                    yield f"data: {json.dumps(view(request, ev), ensure_ascii=False)}\n\n"
                if job.finished and seq >= len(job.events):         # endet erst, wenn das Endereignis (final) gesendet ist
                    return
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.get("/v1/settings/mcp", summary="MCP-Server: Zustand und Warnhinweise")
    def get_mcp():
        return settings.mcp()

    @app.put("/v1/settings/mcp", summary="MCP-Server ein- oder ausschalten (Einschalten nur mit bestätigtem Warnhinweis)")
    def put_mcp(body: McpUpdate):
        return settings.set_mcp(body.enabled, body.level, body.warning_acknowledged, body.content_warning_acknowledged)

    @app.get("/v1/settings/appearance", summary="Darstellung: system, standard, rot_gruen oder hoher_kontrast")
    def get_appearance():
        return {"appearance": settings.data["appearance"],
                "choices": [{"id": k, "name": n, "description": d} for k, (n, d) in APPEARANCES.items()]}

    @app.put("/v1/settings/appearance")
    def put_appearance(body: AppearanceUpdate):
        return {"appearance": settings.set_appearance(body.appearance)}

    @app.get("/v1/settings/speech", summary="Klang der Sprachsynthese in Weg B: Lebendigkeit und Ausdruck (0 bis 1, Vorgabe 0,5)")
    def get_speech():
        return dict(settings.data["speech"])

    @app.put("/v1/settings/speech")
    def put_speech(body: SpeechUpdate):
        return settings.set_speech(body.lebendigkeit, body.ausdruck)

    @app.get("/v1/settings/favorites", summary="Als Favorit markierte Ersatzstimmen (Kennungen)")
    def get_favorites():
        return {"voices": settings.data["favorite_voices"]}

    @app.put("/v1/settings/favorites", summary="Favoriten setzen: vollständige Liste der Stimmkennungen")
    def put_favorites(body: FavoritesUpdate):
        return {"voices": settings.set_favorites(body.voices)}

    @app.get("/v1/settings/pronunciation", summary="Aussprache-Wörterbuch (Schreibung → Ersatzschreibung)")
    def get_pron():
        return {"entries": settings.data["pronunciation"]}

    @app.put("/v1/settings/pronunciation")
    def put_pron(body: PronunciationUpdate):
        return {"entries": settings.set_pronunciation(body.entries)}

    return app
