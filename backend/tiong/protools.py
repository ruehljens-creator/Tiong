"""Pro-Tools-Anbindung über PTSL (gRPC, localhost:31416).

Grundsätze aus Spike 3:
- Export genau der Selektion per BounceTrack (verändert die Session nicht, keine Kopie des Originals).
- Rückweg per ImportAudioToClipList + SpotClipsByID, samplegenau.
- Eine dauerhafte Verbindung hinter einem Lock. Befehle, die die Session ändern, werden nie automatisch wiederholt.
- Jeder Befehl hat ein Zeitlimit: Ein hängendes Pro Tools (offener Dialog) blockiert Tiong nicht dauerhaft.
- Vor Export und Einsetzen muss der Transport stehen. Tiong stoppt die Wiedergabe nie selbst, sondern meldet es.

Mehrere Vorkehrungen sind im Betrieb belegt: Zeitlimit schon beim
Verbinden (py-ptsl meldet sich ohne Deadline an), die Zuordnung der PTSL-Fehler und der Schutz vor dem Shuffle-Modus.

Die ganze Logik hängt an _run() und _version(). Tests ersetzen nur diese beiden (tests/mock_pt.py) und prüfen damit
dieselbe Klasse, die im Betrieb läuft.
"""
from __future__ import annotations
import logging, threading, time
from dataclasses import dataclass, field, asdict, replace
from pathlib import Path

from . import errors
from .i18n import T

log = logging.getLogger("tiong.protools")
MIN_PTSL_VERSION = 2026
BITS = {"Bit16": ("BDepth_16", "PCM_16", 16), "Bit24": ("BDepth_24", "PCM_24", 24), "Bit32Float": ("BDepth_32Float", "FLOAT", 32)}
_PTSL_DEPTH = {depth: ptsl for ptsl, _, depth in BITS.values()}
_RATES = {44100, 48000, 88200, 96000, 176400, 192000}
_FORMATS = {"TF_Mono": 1, "TF_Stereo": 2}
_NOT_SELECTED = ("None", "TAState_None", "False")
TIMEOUT_S = 15.0                      # lesende und kurze Befehle
TIMEOUT_IMPORT_S = 120.0
TIMEOUT_CONNECT_S = 15.0
_BUSY = ("PT_HostIsBusy", "PT_HostNotReady", "PT_CommandTimeout")
_UNSUPPORTED = ("PT_UnsupportedCommand", "SDK_NotImplemented", "SDK_VersionMismatch")
LOCK_WAIT_S = 5.0
SILENCE_PEAK = 10 ** (-60 / 20)           # darunter gilt eine Spur in der Region als stumm


@dataclass
class Context:
    """Was Tiong vor einem Job über die Session wissen muss."""
    session_name: str
    session_dir: str
    sample_rate: int
    bit_depth: int
    subtype: str
    track_name: str
    track_id: str
    channels: int
    sel_in: int
    sel_out: int
    # Weitere Audiospuren, über die die markierte Region reicht (Name, Kennung, Kanäle). Welche davon den O-Ton trägt,
    # entscheidet resolve_source() beim Start am Ton selbst; Pro Tools gibt die Clips einer Region nur mit Avid-Schlüssel heraus.
    others: list = field(default_factory=list)

    @property
    def frames(self) -> int:
        return self.sel_out - self.sel_in

    def public(self) -> dict:
        d = asdict(self); d["frames"] = self.frames; d["seconds"] = round(self.frames / self.sample_rate, 3)
        del d["session_dir"]                                   # der Pfad der Session geht niemanden außerhalb von Tiong etwas an
        d["candidates"] = [self.track_name] + [o[0] for o in self.others]     # Spuren, über die die Region reicht
        del d["others"]
        return d


@dataclass
class Inserted:
    placement: str
    track_name: str
    track_id: str
    start: int
    created_track: bool
    clip_ids: list = field(default_factory=list)
    warnings: list = field(default_factory=list)        # (code, text)


class ProTools:
    def __init__(self, address: str = "127.0.0.1:31416"):
        self.address = address
        self._engine = None
        self._connecting = None
        self._connect_box: dict = {}
        self._timeout = TIMEOUT_S
        self._lock = threading.RLock()
        self.names: set = set()                              # Namen aus Pro Tools, die die MCP-Stufe „Steuerung“ nicht sehen darf

    # --- Verbindung -------------------------------------------------------------------
    def _connect(self):
        if self._engine is None:
            if self._connecting is None:                       # ein fertiger, noch nicht abgeholter Versuch wird unten geerntet
                box: dict = {}

                def work():
                    try:
                        from ptsl import Engine
                        eng = Engine(company_name="Tiong", application_name="Tiong", address=self.address)
                        send = eng.client.raw_client.SendGrpcRequest      # py-ptsl kennt kein Zeitlimit; hier wird es ergänzt
                        eng.client.raw_client.SendGrpcRequest = lambda request, **kw: send(request, timeout=self._timeout, **kw)
                        box["engine"] = eng
                    except Exception as ex:
                        log.info("PTSL-Verbindung fehlgeschlagen: %s", type(ex).__name__)
                self._connecting, self._connect_box = threading.Thread(target=work, name="tiong-ptsl-connect", daemon=True), box
                self._connecting.start()
            self._connecting.join(TIMEOUT_CONNECT_S)           # die Anmeldung selbst hat in py-ptsl keine Deadline
            if self._connecting.is_alive():                    # hängt: beim nächsten Aufruf auf denselben Versuch warten, keinen zweiten stapeln
                raise errors.pt_timeout()
            self._engine, self._connecting = self._connect_box.get("engine"), None
            if self._engine is None:
                raise errors.pt_unreachable()
        return self._engine

    def close(self):
        with self._lock:
            if self._engine is not None:
                try: self._engine.close()
                except Exception: pass
                self._engine = None

    def _version(self) -> int:
        import grpc
        try:
            eng = self._connect()
            self._timeout = TIMEOUT_S                          # nicht das Limit des letzten Befehls erben (ein Bounce darf Minuten dauern)
            return eng.ptsl_version()
        except errors.TiongError:
            raise
        except Exception as ex:
            self.close()
            if isinstance(ex, grpc.RpcError) and ex.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                raise errors.pt_timeout()
            raise errors.pt_unreachable()

    def _run(self, name: str, body: dict, timeout: float = TIMEOUT_S) -> dict:
        """Ein PTSL-Befehl. Ohne automatische Wiederholung."""
        from ptsl import PTSL_pb2 as pt
        import grpc
        with self._lock:
            eng = self._connect()
            self._timeout = timeout
            t = time.perf_counter()
            try:
                out = eng.client.run_command(getattr(pt, "CId_" + name), body) or {}
                log.debug("PTSL %s in %.0f ms", name, (time.perf_counter() - t) * 1000)
                return out
            except grpc.RpcError as ex:
                self.close()
                if ex.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                    log.warning("PTSL %s: keine Antwort nach %.0f s", name, timeout)
                    raise errors.pt_timeout()
                log.warning("PTSL %s: Verbindung verloren (%s)", name, ex.code())
                raise errors.pt_unreachable()
            except Exception as ex:
                msg = str(ex)
                if "PT_NoOpenedSession" in msg:
                    raise errors.no_session()
                if any(k in msg for k in _BUSY):
                    raise errors.pt_timeout()
                if any(k in msg for k in _UNSUPPORTED):
                    log.warning("PTSL %s nicht unterstützt", name)
                    raise errors.TiongError("pt_zu_alt", T("Diese Pro-Tools-Version unterstützt einen benötigten Befehl nicht. Tiong braucht Pro Tools 2026.4 oder neuer.",
                                                         "This version of Pro Tools does not support a required command. Tiong needs Pro Tools 2026.4 or later."), 409)
                log.warning("PTSL %s abgelehnt: %s", name, msg[:300])            # Rohtext nur ins Protokoll
                raise errors.TiongError("pt_fehler", T(f"Pro Tools hat den Schritt „{name}“ abgelehnt. Bitte prüfe, ob in Pro Tools die Wiedergabe "
                                      "läuft oder ein Dialogfenster offen ist, und versuche es erneut. Einzelheiten stehen im Protokoll.",
                                      f"Pro Tools rejected the step “{name}”. Please check whether playback is running or a dialog is open "
                                      "in Pro Tools, then try again. Details are in the log."), 502)

    def _locked(self):
        if not self._lock.acquire(timeout=LOCK_WAIT_S):
            raise errors.TiongError("pt_beschaeftigt", T("Tiong spricht gerade mit Pro Tools. Bitte versuche es gleich noch einmal.",
                                                         "Tiong is talking to Pro Tools right now. Please try again in a moment."), 503)

    # --- Lesen ------------------------------------------------------------------------
    def status(self) -> dict:
        """Billiger Zustands-Check für die Oberfläche. Blockiert einen laufenden Job nicht."""
        if not self._lock.acquire(timeout=0.2):
            return {"reachable": True, "busy": True}
        try:
            try:
                ver = self._version()
            except errors.TiongError:
                return {"reachable": False}
            out = {"reachable": True, "ptsl_version": ver, "supported": ver >= MIN_PTSL_VERSION}
            try:
                out["session"] = self._run("GetSessionName", {}).get("session_name")
            except errors.TiongError:
                out["session"] = None
            return out
        finally:
            self._lock.release()

    def _session(self) -> tuple[str, str, int, str]:
        name = self._run("GetSessionName", {}).get("session_name", "")
        self._remember(name)
        path = self._run("GetSessionPath", {}).get("session_path", {}).get("path", "")
        rate_s = str(self._run("GetSessionSampleRate", {}).get("sample_rate", ""))
        rate = int("".join(c for c in rate_s if c.isdigit()) or 0)
        bits_s = str(self._run("GetSessionBitDepth", {}).get("current_setting", ""))
        return name, str(Path(path).parent), rate, bits_s

    def context(self) -> Context:
        self._locked()
        try:
            ver = self._version()
            if ver < MIN_PTSL_VERSION:
                raise errors.TiongError("pt_zu_alt", T(f"Diese Pro-Tools-Version (PTSL {ver}) ist zu alt. Tiong braucht Pro Tools 2026.4 oder neuer.",
                                                         f"This version of Pro Tools (PTSL {ver}) is too old. Tiong needs Pro Tools 2026.4 or later."), 409)
            name, sdir, rate, bits_s = self._session()
            if rate not in _RATES or bits_s not in BITS:
                log.warning("Session-Format nicht unterstützt: %s, %s", rate, bits_s)
                raise errors.TiongError("format_unbekannt", T("Das Format dieser Session unterstützt Tiong nicht. Möglich sind 44,1 bis 192 kHz "
                                      "mit 16 Bit, 24 Bit oder 32 Bit Float.",
                                      "Tiong does not support the format of this session. Supported are 44.1 to 192 kHz at 16 bit, 24 bit "
                                      "or 32-bit float."), 409)
            # Maßgeblich ist die markierte Region, nicht die Spurauswahl: Ausgewählte Spuren (Namensfeld) können viele O-Töne
            # enthalten und bleiben oft einfach ausgewählt. Spuren ohne Ton (Video, MIDI) in der Region zählen nicht mit.
            region = [t for t in self._all_tracks() if str(t.get("track_attributes", {}).get("has_edit_selection", "None")) not in _NOT_SELECTED]
            audio = [t for t in region if t.get("type") == "TT_Audio"]
            if not region:
                raise errors.no_track()
            if not audio:
                raise errors.not_audio(region[0].get("name", "?"))
            usable = [t for t in audio if t.get("format") in _FORMATS]
            if not usable:
                raise errors.not_audio(audio[0].get("name", "?"))
            t = usable[0]
            others = [(o["name"], o["id"], _FORMATS[o["format"]]) for o in usable[1:]]
            s = self._run("GetEditSelection", {"location_type": "TLType_Samples"})
            a, b = int(s.get("in_time", 0)), int(s.get("out_time", 0))
            if b <= a:
                raise errors.no_selection()
            return Context(name, sdir, rate, BITS[bits_s][2], BITS[bits_s][1], t["name"], t["id"], _FORMATS[t["format"]], a, b, others)
        finally:
            self._lock.release()

    def _remember(self, *names):
        """Namen aus der Session, die Tiong gesehen hat. Die API schwärzt sie für die MCP-Stufe „Steuerung“."""
        known = self.names
        if len(known) > 5000: known.clear()
        known.update(n for n in names if n)

    def _all_tracks(self) -> list[dict]:
        out, offset = [], 0
        while True:
            r = self._run("GetTrackList", {"pagination_request": {"limit": 500, "offset": offset}})
            page = r.get("track_list", [])
            self._remember(*(t.get("name") for t in page))
            out += page; offset += len(page)
            if not page or offset >= int(r.get("pagination_response", {}).get("total", 0)):
                return out

    def transport_stopped(self) -> bool:
        """Steht der Transport? Alles außer „gestoppt“ gilt als laufend – lieber warten als stören."""
        return str(self._run("GetTransportState", {}).get("current_setting", "")).endswith("TransportStopped")

    def require_stopped(self) -> None:
        """Bricht ab, wenn der Transport nicht steht."""
        if not self.transport_stopped():
            raise errors.TiongError("wiedergabe_laeuft", T("In Pro Tools läuft die Wiedergabe oder Aufnahme. Bitte stoppe sie und starte den "
                                  "Auftrag erneut. Die Session wurde nicht verändert.",
                                  "Playback or recording is running in Pro Tools. Please stop it and start the job again. The session was "
                                  "not changed."), 409)

    def check_unchanged(self, ctx: Context) -> None:
        """Vor dem Einsetzen: Ist noch dieselbe Session offen, und gibt es die Quellspur noch? Sonst wird nichts angefasst."""
        name, sdir, rate, bits_s = self._session()
        if (name, sdir, rate) != (ctx.session_name, ctx.session_dir, ctx.sample_rate) or BITS.get(bits_s, (0, 0, 0))[2] != ctx.bit_depth:
            raise errors.TiongError("session_gewechselt", T("In Pro Tools ist inzwischen eine andere Session geöffnet. Das Ergebnis wurde nicht "
                                  "eingesetzt, die Session wurde nicht verändert. Bitte starte den Auftrag in der richtigen Session neu.",
                                  "A different session has been opened in Pro Tools in the meantime. The result was not inserted, the "
                                  "session was not changed. Please start the job again in the right session."), 409)
        if not any(t.get("id") == ctx.track_id and t.get("name") == ctx.track_name for t in self._all_tracks()):
            raise errors.TiongError("spur_fehlt", T(f"Die Spur „{ctx.track_name}“ gibt es nicht mehr oder sie wurde umbenannt. Das Ergebnis wurde "
                                  "nicht eingesetzt, die Session wurde nicht verändert. Bitte starte den Auftrag neu.",
                                  f"The track “{ctx.track_name}” no longer exists or was renamed. The result was not inserted, the session "
                                  "was not changed. Please start the job again."), 409)

    # --- Export -----------------------------------------------------------------------
    def bounce(self, ctx: Context, dest_dir: Path, track_id: str, a: int, b: int, prefix: str) -> Path:
        """Exportiert den Bereich a..b (Samples) einer Spur nach dest_dir. Die Session bleibt unverändert."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        self.require_stopped()
        loc = lambda n: {"location": str(n), "time_type": "TLType_Samples"}
        r = self._run("BounceTrack", {
            "file_name_prefix": prefix, "file_type": "EMFType_WAV",
            "audio_info": {"compression_type": "CType_PCM", "export_format": "EFormat_Mono" if ctx.channels == 1 else "EFormat_Interleaved",
                           "bit_depth": _PTSL_DEPTH[ctx.bit_depth], "sample_rate": f"SRate_{ctx.sample_rate}", "pad_to_frame_boundary": "TBool_False",
                           "delivery_format": "EMDFormat_SingleFile"},
            "location_info": {"import_after_bounce": "TBool_False", "file_destination": "EMFDestination_Directory",
                              "directory": str(dest_dir).rstrip("/") + "/"},     # Pro Tools verlangt den Schrägstrich am Ende
            "offline_bounce": "TBool_True", "src_track_id": track_id, "in_location": loc(a), "out_location": loc(b),
            "automation_options": {"render_volume_automation": False, "render_pan_automation": False}},
            timeout=60.0 + 2.0 * (b - a) / ctx.sample_rate)
        paths = [Path(p) for p in r.get("file_paths", [])]
        if len(paths) != 1 or not paths[0].exists():
            raise errors.TiongError("export_fehlgeschlagen", T("Pro Tools hat den markierten Bereich nicht exportiert. Die Session wurde nicht "
                                  "verändert. Bitte versuche es erneut.",
                                  "Pro Tools did not export the selection. The session was not changed. Please try again."), 502)
        return paths[0]

    def _trimmed_clip(self, ctx: Context, wav: Path, imp: dict, handles: tuple[int, int], warnings: list) -> list:
        """Legt aus der importierten Datei einen Clip ohne den Überhang an (CreateAudioClips). Klappt das nicht, wird eine
        gekürzte Datei importiert. Gibt die Clip-IDs zurück, die eingesetzt werden."""
        from . import wavio
        pre, post = handles
        files = imp["file_list"][0]["destination_file_list"]
        x, sr, sub = wavio.read(wav)
        n = len(x) - pre - post
        smp = lambda v: {"position": int(v), "time_type": "BTType_Samples"}     # als Zahl: Text lehnt Pro Tools ab (PT_InvalidParameter)
        if len(files) == ctx.channels:                               # eine Datei je Kanal (Pro Tools legt Stereo meist so ab)
            src = [(f["file_id"], "SChannel_Mono", 0) for f in files]
        else:                                                        # eine verschachtelte Datei mit allen Kanälen
            src = [(files[0]["file_id"], "SChannel_Left" if k == 0 else "SChannel_Right", k) for k in range(ctx.channels)] \
                if ctx.channels == 2 else [(files[0]["file_id"], "SChannel_Mono", 0)]
        dst = ["SChannel_Mono"] if ctx.channels == 1 else ["SChannel_Left", "SChannel_Right"]
        try:
            r = self._run("CreateAudioClips", {"clip_list": [{
                "name": wav.stem, "channel_format": "SFormat_Mono" if ctx.channels == 1 else "SFormat_Stereo",
                # Der Clip zeigt den Teil der Datei zwischen den Überhängen (src_start/end_point; in Pro Tools 2026 geprüft –
                # start/end_point allein ergeben einen stummen Clip). Die Datei bleibt ganz: Die Kanten lassen sich aufziehen.
                "clip_info": [{"file_id": fid, "src_start_point": smp(pre), "src_end_point": smp(pre + n),
                               "src_channel": {"name": ch, "index": idx}, "dst_channel": {"name": dst[k], "index": k}}
                              for k, (fid, ch, idx) in enumerate(src)]}]})
            ids = [c for e in r.get("clip_list", []) for c in e.get("clip_ids", [])]
            if len(ids) == ctx.channels:
                return ids
            log.warning("CreateAudioClips: %s statt %s Clips", len(ids), ctx.channels)
        except errors.TiongError as ex:
            if ex.code == "pt_antwortet_nicht":
                raise
            log.warning("CreateAudioClips abgelehnt (%s)", ex.code)
        # Rückweg: dieselbe Fassung ohne Überhang importieren
        short = wav.with_name(wav.stem + "_ohne_ueberhang.wav")
        wavio.write(short, x[pre:pre + n], sr, sub)
        try:
            imp2 = self._run("ImportAudioToClipList", {"file_list": [str(short)], "audio_operations": "AOperations_CopyAudio"}, timeout=TIMEOUT_IMPORT_S)
        finally:
            short.unlink(missing_ok=True)
        if imp2.get("failure_list"):
            raise errors.TiongError("import_fehlgeschlagen", T("Pro Tools konnte das Ergebnis nicht importieren. Bitte prüfe den freien "
                                  "Speicherplatz der Session und versuche es erneut.",
                                  "Pro Tools could not import the result. Please check the free disk space of the session and try again."), 502)
        warnings.append(("ohne_ueberhang", T(f"Pro Tools hat den Clip mit Überhang nicht angenommen. Das Ergebnis liegt deshalb ohne Überhang in der "
                         f"Session; die Clipkanten lassen sich nicht aufziehen. In der Clipliste liegt zusätzlich ein unbenutzter Clip „{wav.stem}“, "
                         "den du löschen kannst.",
                         f"Pro Tools did not accept the clip with handles. The result is therefore in the session without handles; the clip "
                         f"edges cannot be extended. There is also an unused clip “{wav.stem}” in the clip list that you can delete.")))
        return [c for f in imp2["file_list"][0]["destination_file_list"] for c in f["clip_id_list"]]

    def bounce_selection(self, ctx: Context, dest_dir: Path, pre: int = 0, post: int = 0) -> Path:
        """Exportiert die Markierung, mit pre Samples davor und post Samples dahinter (Überhang)."""
        return self.bounce(ctx, dest_dir, ctx.track_id, ctx.sel_in - pre, ctx.sel_out + post, "quelle_")

    def resolve_source(self, ctx: Context, dest_dir: Path, pre: int = 0, post: int = 0) -> tuple[Context, Path]:
        """Exportiert den O-Ton samt Überhang. Reicht die Region über mehrere Spuren, gilt die einzige, auf der in der Region
        Ton liegt (geprüft wird nur die Markierung selbst, nicht der Überhang).

        Die Exporte der übrigen Spuren werden sofort gelöscht. Liegt auf keiner oder auf mehreren Ton, wird nichts verarbeitet.
        """
        if not ctx.others:
            return ctx, self.bounce_selection(ctx, dest_dir, pre, post)
        from . import wavio
        import numpy as np
        candidates = [(ctx.track_name, ctx.track_id, ctx.channels)] + list(ctx.others)
        with_sound = []
        for name, tid, ch in candidates:
            c = replace(ctx, track_name=name, track_id=tid, channels=ch, others=[])
            path = self.bounce_selection(c, dest_dir, pre, post)
            try:
                x, _, _ = wavio.read(path)
                x = x[pre:pre + ctx.frames]
                loud = x.size and float(np.max(np.abs(x))) > SILENCE_PEAK
            except Exception:
                Path(path).unlink(missing_ok=True); raise
            if loud:
                with_sound.append((c, path))
            else:
                Path(path).unlink(missing_ok=True)
        if len(with_sound) == 1:
            return with_sound[0]
        for _, path in with_sound:
            Path(path).unlink(missing_ok=True)
        if not with_sound:
            raise errors.TiongError("region_still", T(f"Die markierte Region reicht über {len(candidates)} Audiospuren, aber auf keiner liegt dort Ton. "
                                  "Bitte markiere den O-Ton. Die Session wurde nicht verändert.",
                                  f"The selection spans {len(candidates)} audio tracks, but none of them has sound there. Please select the "
                                  "recording. The session was not changed."), 409)
        raise errors.TiongError("mehrere_spuren", T(f"Die markierte Region reicht über {len(candidates)} Audiospuren, und auf {len(with_sound)} davon liegt Ton. "
                              "Tiong verarbeitet einen O-Ton auf genau einer Spur. Bitte markiere den O-Ton nur auf seiner Spur. "
                              "Die Session wurde nicht verändert.",
                              f"The selection spans {len(candidates)} audio tracks, and {len(with_sound)} of them have sound there. Tiong "
                              "processes a recording on exactly one track. Please select the recording on its track only. The session was "
                              "not changed."), 409)

    # --- Rückweg ----------------------------------------------------------------------
    def insert(self, ctx: Context, wav: Path, placement: str, suffix: str = ".tiong", after: str | None = None,
               handles: tuple[int, int] = (0, 0)) -> Inserted:
        """Setzt wav samplegenau an den Selektionsanfang: placement 'new_track' (direkt unter der Quelle) oder 'replace'.

        handles = (vorn, hinten): So viele Samples Überhang trägt wav vor und hinter dem sichtbaren Teil. Tiong legt dann aus der
        Datei einen Clip an, der genau den sichtbaren Teil zeigt; der Überhang bleibt in der Datei und lässt sich in Pro Tools
        durch Aufziehen der Clipkanten holen. Kann Pro Tools das nicht, setzt Tiong eine Fassung ohne Überhang ein und sagt es.

        Die neue Spur heißt wie die Quelle plus suffix und liegt direkt unter der Spur after (ohne Angabe: unter der Quelle).

        Bis zum Import bleibt die Session unberührt. Scheitert ein Schritt danach, wird eine angelegte Spur wieder entfernt;
        der importierte Clip lässt sich über PTSL nicht löschen und wird in der Fehlermeldung beim Namen genannt.
        """
        self._locked()
        try:
            self.check_unchanged(ctx)
            self.require_stopped()
            warnings: list = []
            try:
                imp = self._run("ImportAudioToClipList", {"file_list": [str(wav)], "audio_operations": "AOperations_CopyAudio"}, timeout=TIMEOUT_IMPORT_S)
            except errors.TiongError as ex:
                if ex.code != "pt_antwortet_nicht":
                    raise
                raise errors.TiongError("einsetzen_unklar", T("Pro Tools hat beim Importieren nicht geantwortet. Ob der Import noch ausgeführt wird, "
                                      f"weiß Tiong nicht. Bitte schließe offene Dialoge in Pro Tools und sieh in der Clipliste nach, ob dort ein Clip „{wav.stem}“ "
                                      "liegt; lösche ihn, bevor du neu startest. Auf den Spuren wurde nichts verändert.",
                                      "Pro Tools did not respond while importing. Tiong does not know whether the import is still running. "
                                      f"Please close any open dialogs in Pro Tools and check the clip list for a clip “{wav.stem}”; delete it "
                                      "before you start again. Nothing was changed on the tracks."), 504, session_changed=True)
            if imp.get("failure_list"):
                log.warning("Import abgelehnt: %s", str(imp["failure_list"][0].get("failure_message", ""))[:200])
                raise errors.TiongError("import_fehlgeschlagen", T("Pro Tools konnte das Ergebnis nicht importieren. Die Session wurde nicht "
                                      "verändert. Bitte prüfe den freien Speicherplatz der Session und versuche es erneut.",
                                      "Pro Tools could not import the result. The session was not changed. Please check the free disk space "
                                      "of the session and try again."), 502)
            created_id, old_mode = None, None
            try:
                clip_ids = [c for f in imp["file_list"][0]["destination_file_list"] for c in f["clip_id_list"]]
                if any(handles):
                    clip_ids = self._trimmed_clip(ctx, wav, imp, handles, warnings) or clip_ids
                track_id, track_name = ctx.track_id, ctx.track_name
                if placement == "new_track":
                    r = self._run("CreateNewTracks", {"number_of_tracks": 1, "track_name": ctx.track_name + suffix,
                                                      "track_format": "TF_Mono" if ctx.channels == 1 else "TF_Stereo", "track_type": "TT_Audio",
                                                      "track_timebase": "TTB_Samples", "insertion_point_position": "TIPoint_After",
                                                      "insertion_point_track_name": after or ctx.track_name})
                    track_id = created_id = r["created_track_ids"][0]; track_name = r["created_track_names"][0]
                mode = str(self._run("GetEditMode", {}).get("current_setting", ""))
                if "Shuffle" in mode:                                # im Shuffle-Modus würde alles Folgende auf der Spur verschoben
                    self._run("SetEditMode", {"edit_mode": "EMO_Slip"}); old_mode = mode
                self._run("SpotClipsByID", {"src_clips": clip_ids, "dst_track_id": track_id,
                                            "dst_location_data": {"location_type": "SLType_Start", "location": {"location": str(ctx.sel_in), "time_type": "TLType_Samples"}}})
            except Exception as ex:                                  # jede Ausnahme, nicht nur gemeldete PTSL-Fehler
                log.warning("Einsetzen gescheitert (%s)", ex.code if isinstance(ex, errors.TiongError) else type(ex).__name__)
                if isinstance(ex, errors.TiongError) and ex.code == "pt_antwortet_nicht":      # Ausgang unbekannt: keine Entwarnung geben
                    raise errors.TiongError("einsetzen_unklar", T("Pro Tools hat beim Einsetzen nicht mehr geantwortet. Ob das Ergebnis eingesetzt wurde, "
                                          "weiß Tiong nicht. Bitte schließe offene Dialoge in Pro Tools und prüfe die markierte Stelle, die Spur "
                                          f"„{ctx.track_name}{suffix}“ und die Clipliste (Clip „{wav.stem}“), bevor du neu startest. Was dort zu viel ist, "
                                          "kannst du löschen oder mit „Rückgängig“ zurücknehmen.",
                                          "Pro Tools stopped responding while inserting. Tiong does not know whether the result was inserted. "
                                          f"Please close any open dialogs in Pro Tools and check the selection, the track “{ctx.track_name}{suffix}” and "
                                          f"the clip list (clip “{wav.stem}”) before you start again. You can delete anything extra there or "
                                          "remove it with Undo."), 504, session_changed=True)
                rest = T(f"In der Clipliste liegt ein unbenutzter Clip „{wav.stem}“; du kannst ihn dort löschen.",
                         f"There is an unused clip “{wav.stem}” in the clip list; you can delete it there.") if not any(handles) else \
                    T(f"In der Clipliste liegen bis zu zwei unbenutzte Clips mit dem Namen „{wav.stem}“; du kannst sie dort löschen.",
                      f"There are up to two unused clips named “{wav.stem}” in the clip list; you can delete them there.")
                if created_id is not None:
                    try: self._run("DeleteTracks", {"track_ids": [created_id]})
                    except Exception: rest += T(f" Außerdem ist eine leere Spur „{ctx.track_name}{suffix}“ stehen geblieben; bitte lösche auch sie.",
                                                f" An empty track “{ctx.track_name}{suffix}” was also left behind; please delete it too.")
                raise errors.TiongError("einsetzen_fehlgeschlagen", T("Das Ergebnis konnte nicht eingesetzt werden. Auf den Spuren wurde nichts "
                                      f"verändert, der O-Ton ist unberührt. {rest}",
                                      f"The result could not be inserted. Nothing was changed on the tracks, the recording is untouched. {rest}"),
                                      502, session_changed=True)
            finally:
                if old_mode:
                    try: self._run("SetEditMode", {"edit_mode": old_mode})
                    except Exception:
                        log.warning("Edit-Modus konnte nicht zurückgestellt werden")
                        warnings.append(("edit_modus", T("Tiong hat den Edit-Modus für das Einsetzen von „Shuffle“ auf „Slip“ gestellt und konnte ihn "
                                         "nicht zurückstellen. Bitte stelle ihn in Pro Tools wieder ein.",
                                         "Tiong switched the edit mode from Shuffle to Slip for inserting and could not switch it back. "
                                         "Please set it again in Pro Tools.")))
            # Die Spurauswahl fasst Tiong nicht an: Maßgeblich ist die markierte Region, und wer weiterarbeitet, behält seine Auswahl.
            return Inserted(placement, track_name, track_id, ctx.sel_in, created_id is not None, clip_ids, warnings)
        finally:
            self._lock.release()
