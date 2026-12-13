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
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from . import __version__, errors, i18n, netguard, voices
from .i18n import T
from .config import Config
from .jobs import JobManager, protection
from .settings import APPEARANCES, Settings, appearances


class ExtractOptions(BaseModel):
    """Stimme freistellen: „vordergrund“ hebt die Stimme um gain_db über den Rest, „isolieren“ lässt nur sie übrig.
    speaker „auto“: Tiong erkennt die Stimmen und wartet auf die Auswahl; „referenz“: die zuvor gemerkte Stimme;
    „alle“: jede erkannte Stimme isoliert auf eine eigene neue Spur (ohne Auswahl, ohne Verfremdung)."""
    output: Literal["vordergrund", "isolieren"] = "vordergrund"
    gain_db: float = Field(default=12.0, ge=3.0, le=30.0)
    speaker: Literal["auto", "referenz", "alle"] = "auto"


class JobRequest(BaseModel):
    """mode a, b: verfremden (voice nötig). f: Stimme freistellen (voice nur, um die freigestellte Person zusätzlich zu
    verfremden). r: die Stimme der markierten Stelle als Referenz fürs Freistellen merken (verändert die Session nicht).
    e: Editor (Expertenmodus) – Ebenen berechnen, bearbeiten, dann einsetzen."""
    mode: Literal["a", "b", "f", "r", "e"]
    voice: Optional[str] = None
    placement: Literal["new_track", "replace"] = "new_track"
    language: Literal["de", "en"] = "de"          # Sprache des O-Tons (Weg B: Erkennung, Aussprache, Zahlen)
    extract: Optional[ExtractOptions] = None


class LoudnessRequest(BaseModel):
    """Lautheit ausgleichen: Bereich t0..t1 (leer = die ganze Stelle), Schwankungen höchstens um max_db ausgleichen,
    window_s = Reaktionszeit (über so viele Sekunden wird gemittelt; klein = schnell, groß = langsam),
    target_lufs = Ziel für die Sprache (Momentary-Median; null = die Stelle behält ihre Lautheit)."""
    t0: Optional[float] = Field(default=None, ge=0, le=86400)
    t1: Optional[float] = Field(default=None, ge=0, le=86400)
    max_db: float = Field(default=12.0, ge=1, le=12)
    window_s: float = Field(default=0.7, ge=0.2, le=5.0)
    target_lufs: Optional[float] = Field(default=-23.0, ge=-40, le=-10)


class EditorOp(BaseModel):
    """Eine Bearbeitung im Editor. type gain: layer, db, t0, t1, optional f0, f1, fade_ms. gainline: layer, points [[t, db], …]
    (leer = Linie entfernen). profil: t0, t1 (wo), p0, p1 (Rauschprofil), db (höchste Dämpfung). brumm: t0, t1, hz (50/60),
    harmonics. Zeiten in Sekunden ab Beginn der Bearbeitung (samt Überhang), Pegel in Dezibel."""
    type: Literal["gain", "gainline", "profil", "brumm"]
    layer: str = Field(default="alle", max_length=40)
    db: float = 0.0
    t0: Optional[float] = None
    t1: Optional[float] = None
    f0: Optional[float] = None
    f1: Optional[float] = None
    fade_ms: Optional[float] = None
    points: Optional[list[tuple[float, float]]] = Field(default=None, max_length=2000)
    p0: Optional[float] = None
    p1: Optional[float] = None
    hz: Optional[float] = None
    harmonics: Optional[int] = None


class SpeakerChoice(BaseModel):
    index: int = Field(ge=0, le=64)


class LanguageUpdate(BaseModel):
    ui: Literal["de", "en"]                        # Sprache der Oberfläche und aller Meldungen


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


class HandleUpdate(BaseModel):
    seconds: float = Field(ge=0.0, le=5.0)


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
_MCP_CONTROL = re.compile(r"(GET /v1/(status|protools/context|voices|voices/[^/]+/preview|modes|docs|docs/[^/]+|settings/mcp|settings/appearance|settings/favorites|settings/handles|settings/speech|settings/language|jobs/[^/]+|jobs/[^/]+/events|jobs/[^/]+/speakers|extract/reference)"
                          r"|POST /v1/(jobs|jobs/[^/]+/cancel|jobs/[^/]+/speaker))")       # Hörproben der Sprecher sind O-Ton: nie über MCP
_MCP_CONTENT = re.compile(r"((GET|PUT) /v1/(jobs/[^/]+/transcript|settings/pronunciation)|POST /v1/jobs/[^/]+/approve)")
DOCS_DIR = Path(__file__).parent / "docs"
DOCS = {"handbuch": ("Handbuch", "Manual"), "lizenzen": ("Lizenzen", "Licenses"), "lizenztexte": ("Lizenztexte im Wortlaut", "Full license texts")}
_NAME_KEYS = {"session_name", "track_name", "track", "session"}
_NAME_LISTS = {"candidates"}                             # Listen von Spurnamen: Anzahl bleibt sichtbar, Namen nicht
def hidden() -> str: return T("(Name verborgen)", "(name hidden)")


def _hide(data, names):
    """Für die MCP-Stufe „Steuerung“: Namen von Session, Spuren und Clips entfernen – in Feldern und in Texten."""
    if isinstance(data, dict):
        return {k: (None if k in _NAME_KEYS and isinstance(v, str) else
                    [hidden()] * len(v) if k in _NAME_LISTS and isinstance(v, list) else _hide(v, names)) for k, v in data.items()}
    if isinstance(data, list):
        return [_hide(v, names) for v in data]
    if isinstance(data, str):
        for n in names:                                  # Tiong setzt Namen in Texten immer in „…“ bzw. “…”; Clips beginnen mit dem Spurnamen
            data = re.sub("„" + re.escape(n) + "[^“]*“", "„" + hidden() + "“", data)
            data = re.sub("“" + re.escape(n) + "[^”]*”", "“" + hidden() + "”", data)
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
            return _err("abgelehnt", T("Anfrage abgelehnt.", "Request rejected."), 403)
        got = request.headers.get("x-tiong-token", "").encode("utf-8", "replace")
        if got and secrets.compare_digest(got, token):
            return await call_next(request)
        if got and secrets.compare_digest(got, mcp_token):
            path = request.url.path
            if not settings.data["mcp_enabled"]:
                return _err("mcp_aus", T("Der MCP-Server ist ausgeschaltet. Er lässt sich nur in Tiong selbst einschalten.",
                                            "The MCP server is off. It can only be turned on in Tiong itself."), 403)
            if path.startswith("/v1/settings/mcp") and request.method != "GET":
                return _err("nur_in_tiong", T("Der MCP-Server lässt sich nur in Tiong selbst ein- und ausschalten.",
                                                 "The MCP server can only be turned on and off in Tiong itself."), 403)
            what = f"{request.method} {path.rstrip('/')}"
            if _MCP_CONTENT.fullmatch(what):
                if settings.data["mcp_level"] != "inhalte":
                    return _err("stufe_inhalte_noetig", T("Transkript lesen, ändern und freigeben geht über den MCP-Server nur in der Stufe „Inhalte“. "
                                "Die Stufe lässt sich nur in Tiong selbst einschalten. Bitte gib das Transkript im Tiong-Fenster frei.",
                                "Reading, changing and approving the transcript via the MCP server is only possible at the “Content” level. "
                                "That level can only be turned on in Tiong itself. Please approve the transcript in the Tiong window."), 403)
                settings.audit(f"MCP, Stufe Inhalte: {request.method} {'Aussprache-Wörterbuch' if 'pronunciation' in path else path.rsplit('/', 1)[-1]}")
            elif not _MCP_CONTROL.fullmatch(what):
                return _err("nicht_ueber_mcp", T("Das geht über den MCP-Server nicht, nur in Tiong selbst.",
                                                    "This is not possible via the MCP server, only in Tiong itself."), 403)
            request.state.hide_names = settings.data["mcp_level"] != "inhalte"
            return await call_next(request)
        return _err("token_fehlt", T("Zugangstoken fehlt oder ist falsch.", "Access token missing or wrong."), 401)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, ex: RequestValidationError):
        fields = sorted({str(e["loc"][-1]) for e in ex.errors() if e.get("loc")})
        if i18n.language() == "en":
            text = ("The request is incomplete or contains invalid values" + (": " + ", ".join(f"“{f}”" for f in fields) if fields else "")
                    + ". The allowed values are listed in the API description.")
        else:
            text = ("Die Anfrage ist unvollständig oder enthält ungültige Werte" + (": " + ", ".join(f"„{f}“" for f in fields) if fields else "")
                    + ". Die erlaubten Werte stehen in der API-Beschreibung.")
        return _err("eingabe_ungueltig", text, 422, fields=fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_, ex: StarletteHTTPException):
        if ex.status_code == 404:
            return _err("unbekannt", T("Diese Adresse gibt es in der Tiong-API nicht.", "This address does not exist in the Tiong API."), 404)
        if ex.status_code == 405:
            return _err("methode_falsch", T("Diese Adresse gibt es, aber nicht mit dieser Methode.", "This address exists, but not with this method."), 405)
        return _err("anfrage_fehlgeschlagen", T("Die Anfrage konnte nicht verarbeitet werden.", "The request could not be processed."), ex.status_code)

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
            code, sev, text = "verstoss", "fehler", T(f"Achtung: Tiong hat {len(v)} Verbindungsversuche nach außen blockiert. Bitte melde das der Technik.",
                                         f"Caution: Tiong blocked {len(v)} outbound connection attempts. Please report this to your technical support.")
        elif sb:
            code, sev, text = "gesperrt", "ok", T("Netzsperre aktiv: Tiong kann nur mit diesem Rechner sprechen.",
                                    "Network lock active: Tiong can only talk to this computer.")
        else:
            code, sev, text = "ungesichert", "fehler", T("Achtung: Die Netzsperre des Systems ist nicht aktiv.", "Caution: the system's network lock is not active.")
        return {"code": code, "severity": sev, "state_text": text, "sandbox": sb, "guard_active": netguard.installed(), "violations": v}

    def pt_status() -> dict:
        st = protools.status()
        if not st.get("reachable"):
            code, sev, text = "nicht_erreichbar", "fehler", T("Pro Tools ist nicht erreichbar. Bitte starte Pro Tools.", "Pro Tools cannot be reached. Please start Pro Tools.")
        elif st.get("busy"):
            code, sev, text = "beschaeftigt", "info", T("Tiong arbeitet gerade mit Pro Tools.", "Tiong is working with Pro Tools right now.")
        elif not st.get("supported", True):
            code, sev, text = "zu_alt", "fehler", T("Diese Pro-Tools-Version ist zu alt. Tiong braucht Pro Tools 2026.4 oder neuer.",
                                       "This version of Pro Tools is too old. Tiong needs Pro Tools 2026.4 or later.")
        elif not st.get("session"):
            code, sev, text = "keine_session", "warnung", T("Pro Tools läuft, aber es ist keine Session geöffnet.", "Pro Tools is running, but no session is open.")
        else:
            code, sev, text = "bereit", "ok", T("Pro Tools ist verbunden.", "Pro Tools is connected.")
        return {**st, "code": code, "severity": sev, "state_text": text}

    @app.get("/v1/status", summary="Gesamtzustand für die Oberfläche")
    def status(request: Request):
        j = jobs.current
        m = settings.mcp()
        return view(request, {"version": __version__, "arch": platform.machine(), "protools": pt_status(),
                "engines": {"stimmumwandlung": avail(converter), "spracherkennung": avail(recognizer), "sprachsynthese": avail(synthesizer),
                            "freistellen": bool(getattr(converter, "separation_ok", lambda: hasattr(converter, "analyze"))()),
                            "editor": bool(getattr(converter, "denoise_ok", lambda: hasattr(converter, "denoise"))())},
                "reference": jobs.reference_public(),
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
        return {"docs": [{"id": i, "title": T(*t)} for i, t in DOCS.items()]}

    @app.get("/v1/docs/{doc_id}", summary="Handbuch oder Lizenzen als Markdown-Text")
    def doc(doc_id: str):
        if doc_id not in DOCS:
            raise errors.TiongError("dokument_unbekannt", T("Dieses Dokument gibt es nicht.", "This document does not exist."), 404)
        path = DOCS_DIR / f"{doc_id}.md"
        if i18n.language() == "en" and (DOCS_DIR / f"{doc_id}_en.md").is_file():      # Lizenztexte gibt es nur im Wortlaut
            path = DOCS_DIR / f"{doc_id}_en.md"
        return {"id": doc_id, "title": T(*DOCS[doc_id]), "markdown": path.read_text(encoding="utf-8")}

    @app.get("/v1/modes", summary="Die beiden Verfremdungswege und was sie schützen")
    def modes():
        return {"a": {"name": T("Stimmumwandlung", "Voice conversion"), "timing": T("bleibt samplegenau erhalten", "stays sample-accurate"), **protection("a")},
                "b": {"name": T("Transkript und neue Sprachaufnahme", "Transcript and new voice recording"),
                      "timing": T("wählbar: so lang wie die markierte Stelle oder natürliche Sprechlänge; jeder Satz beginnt an seiner Stelle",
                                  "selectable: same length as the selection or natural speaking length; each sentence starts at its place"),
                      **protection("b")},
                "f": {"name": T("Stimme freistellen", "Isolate a voice"), "timing": T("bleibt samplegenau erhalten", "stays sample-accurate"),
                      **protection("f")}}

    @app.post("/v1/jobs", status_code=202, summary="Markierten Bereich verarbeiten")
    def start_job(request: Request, req: JobRequest):
        if req.mode in ("a", "b") and not req.voice:
            raise errors.invalid(T("Bitte wähle eine Ersatzstimme.", "Please choose a replacement voice."))
        voice = voices.get_voice(cfg.voices_dir, req.voice) if req.voice and req.mode != "r" else None
        opts = (req.extract or ExtractOptions()).model_dump() if req.mode == "f" else None
        return view(request, jobs.start(req.mode, voice, req.placement, req.language, opts).public())

    @app.get("/v1/extract/reference", summary="Freistellen: Ist eine Referenzstimme gemerkt?")
    def get_reference():
        return jobs.reference_public()

    @app.delete("/v1/extract/reference", summary="Freistellen: gemerkte Referenzstimme verwerfen")
    def delete_reference():
        return jobs.clear_reference()

    @app.get("/v1/jobs/{job_id}/speakers", summary="Freistellen: erkannte Stimmen (nur während der Auswahl)")
    def get_speakers(job_id: str):
        return {"speakers": jobs.speaker_list(job_id),
                "next_actions": [T("Stimme wählen", "Choose a voice") + f": POST /v1/jobs/{job_id}/speaker", T("Abbrechen", "Cancel") + f": POST /v1/jobs/{job_id}/cancel"]}

    @app.get("/v1/jobs/{job_id}/speakers/{index}/preview", summary="Freistellen: Hörprobe einer erkannten Stimme (WAV, nur in Tiong selbst)")
    def speaker_preview(job_id: str, index: int):
        return Response(jobs.speaker_preview(job_id, index), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/v1/jobs/{job_id}/speaker", summary="Freistellen: Stimme wählen und weiterrechnen")
    def choose_speaker(request: Request, job_id: str, body: SpeakerChoice):
        return view(request, jobs.choose_speaker(job_id, body.index).public())

    @app.get("/v1/jobs/{job_id}/editor", summary="Editor: Ebenen, Bearbeitungen, Länge (nur während der Bearbeitung)")
    def editor_info(request: Request, job_id: str):
        return view(request, jobs.editor_info(job_id))

    @app.post("/v1/jobs/{job_id}/editor/ops", summary="Editor: Bearbeitung hinzufügen")
    def editor_op(request: Request, job_id: str, op: EditorOp):
        return view(request, jobs.editor_apply(job_id, op.model_dump(exclude_none=True)))

    @app.post("/v1/jobs/{job_id}/editor/undo", summary="Editor: letzte Bearbeitung rückgängig")
    def editor_undo(request: Request, job_id: str):
        return view(request, jobs.editor_undo(job_id))

    @app.post("/v1/jobs/{job_id}/editor/redo", summary="Editor: rückgängig Gemachtes wiederherstellen")
    def editor_redo(request: Request, job_id: str):
        return view(request, jobs.editor_undo(job_id, redo=True))

    @app.get("/v1/jobs/{job_id}/editor/audio", summary="Editor: zum Abhören – original, ergebnis, differenz oder ebene:<id> (WAV, nur in Tiong selbst)")
    def editor_audio(job_id: str, part: str = Query("ergebnis", max_length=50), t0: float = Query(0.0, ge=0, le=86400), t1: float = Query(86400, ge=0, le=86400)):
        return Response(jobs.editor_audio(job_id, part, t0, t1), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/v1/jobs/{job_id}/editor/lautheit", summary="Editor: Vorschlag für die Gainline, der die Sprache gleichmäßig laut macht (setzt nichts)")
    def editor_loudness(request: Request, job_id: str, body: LoudnessRequest):
        return view(request, jobs.editor_loudness(job_id, body.t0, body.t1, body.max_db, body.window_s, body.target_lufs))

    @app.post("/v1/jobs/{job_id}/editor/finish", summary="Editor: Bearbeitung abschließen und Ergebnis einsetzen")
    def editor_finish(request: Request, job_id: str):
        return view(request, jobs.editor_finish(job_id).public())

    @app.get("/v1/jobs/{job_id}", summary="Zustand eines Auftrags")
    def get_job(request: Request, job_id: str):
        return view(request, jobs.get(job_id).public())

    @app.post("/v1/jobs/{job_id}/cancel", summary="Auftrag abbrechen")
    def cancel_job(request: Request, job_id: str):
        return view(request, jobs.cancel(job_id).public())

    @app.get("/v1/jobs/{job_id}/transcript", summary="Transkript lesen (nur während der Freigabe)")
    def get_transcript(job_id: str):
        return {"segments": jobs.transcript(job_id),
                "next_actions": [T("Transkript ändern: PUT auf diese Adresse", "Change transcript: PUT to this address"),
                                 T("Freigeben", "Approve") + f": POST /v1/jobs/{job_id}/approve", T("Abbrechen", "Cancel") + f": POST /v1/jobs/{job_id}/cancel"]}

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
                "choices": appearances()}

    @app.put("/v1/settings/appearance")
    def put_appearance(body: AppearanceUpdate):
        return {"appearance": settings.set_appearance(body.appearance)}

    @app.get("/v1/settings/language", summary="Sprache der Oberfläche und aller Meldungen: de oder en")
    def get_language():
        return {"ui": settings.data["ui_language"]}

    @app.put("/v1/settings/language")
    def put_language(body: LanguageUpdate):
        return {"ui": settings.set_language(body.ui)}

    @app.get("/v1/settings/speech", summary="Klang der Sprachsynthese in Weg B: Lebendigkeit und Ausdruck (0 bis 1, Vorgabe 0,5)")
    def get_speech():
        return dict(settings.data["speech"])

    @app.put("/v1/settings/speech")
    def put_speech(body: SpeechUpdate):
        return settings.set_speech(body.lebendigkeit, body.ausdruck)

    @app.get("/v1/settings/handles", summary="Überhang (Handles): Sekunden, die Tiong vor und hinter der Markierung mitbearbeitet (0 bis 5, Vorgabe 1)")
    def get_handles():
        return {"seconds": settings.data["handle_s"]}

    @app.put("/v1/settings/handles")
    def put_handles(body: HandleUpdate):
        return {"seconds": settings.set_handles(body.seconds)}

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
