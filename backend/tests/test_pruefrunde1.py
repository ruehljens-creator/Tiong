"""Tests zu Quellenschutz, Aufräumen und PTSL."""
import json, os, signal, stat, subprocess, sys, threading, time
from pathlib import Path
import numpy as np, pytest
from tiong import errors, netguard, wavio
from conftest import MCP_TOKEN, TOKEN
from test_jobs_api import start, temp_leer, wait_state

BACKEND = Path(__file__).parent.parent


# --- Quellenschutz ----------------------------------------------------------------------------
def test_weg_b_ersatz_laesst_kein_original_stehen(rig):
    """Kürzere Synthese auf der Quellspur: Der Rest der Selektion ist Stille, nie die Originalstimme."""
    original = rig.pt.render("OTon", 720000, 1080000).copy()
    rig.tts.spc = 0.02
    jid = start(rig, "b", "replace"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and j["result"]["placement"] == "replace" and j["result"]["frames"] == 360000
    jetzt = rig.pt.render("OTon", 720000, 1080000)
    assert np.all(jetzt[-48000:] == 0) and np.max(np.abs(original[-48000:])) > 0.01
    gleich = np.isclose(jetzt, original, atol=1e-6) & (np.abs(original) > 1e-3)
    assert gleich.mean() < 0.01                                      # nirgends in der Selektion steht noch das Original


@pytest.mark.parametrize("mode", ["a", "b"])
def test_original_als_referenz_gesperrt_in_beiden_wegen(rig, mode):
    rig.vc.similarity = rig.tts.similarity = 0.91                    # Stimmabdruck der Referenz gleicht der Quelle
    j = wait_state(rig, start(rig, mode), ("fehler", "fertig", "freigabe")); rig.jobs.wait()
    assert j["state"] == "fehler" and j["error"]["code"] == "original_als_referenz" and j["error"]["session_changed"] is False
    assert "ImportAudioToClipList" not in rig.pt.calls and rig.tts.texts == [] and temp_leer(rig)


def test_quelle_liegt_waehrend_der_freigabe_nicht_auf_der_platte(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    assert [p for p in rig.cfg.temp_dir.rglob("*") if p.is_file()] == []
    rig.client.post(f"/v1/jobs/{jid}/cancel"); wait_state(rig, jid, ("abgebrochen",))


def test_freigabe_laeuft_ab_und_verwirft_das_transkript(rig):
    rig.cfg.approval_timeout_s = 0.2
    j = wait_state(rig, start(rig, "b"), ("fehler",)); rig.jobs.wait()
    assert j["error"]["code"] == "freigabe_abgelaufen" and rig.jobs.current.segments is None and rig.tts.texts == []


def test_dienstende_bricht_ab_und_leert_temp(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.jobs.shutdown(); rig.jobs.wait()
    assert rig.jobs.current.segments is None and temp_leer(rig) and rig.jobs.current.state == "abgebrochen"


# --- Ergebnis prüfen ---------------------------------------------------------------------------
def test_position_wird_in_pro_tools_nachgemessen(rig):
    j = wait_state(rig, start(rig), ("fertig", "fehler")); rig.jobs.wait()
    assert j["result"]["verified"] is True and j["result"]["position_offset_samples"] == 0 and j["warnings"] == []
    assert rig.pt.calls.count("BounceTrack") == 2 and temp_leer(rig)


def test_versatz_in_pro_tools_wird_bemerkt(rig):
    rig.pt.spot_offset = 3
    j = wait_state(rig, start(rig), ("fertig", "fehler")); rig.jobs.wait()
    assert j["result"]["verified"] is False and j["result"]["position_offset_samples"] == 3
    assert j["warnings"][0]["code"] == "position_abweichung" and "3 Samples zu spät" in j["warnings"][0]["text"]


@pytest.mark.parametrize("kaputt", [lambda m: np.full_like(m, np.nan), lambda m: np.zeros_like(m)])
def test_nan_oder_stille_wird_nicht_eingesetzt(rig, kaputt):
    rig.vc.result = kaputt
    j = wait_state(rig, start(rig, placement="replace"), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fehler" and j["error"]["code"] == "ergebnis_unbrauchbar" and "ImportAudioToClipList" not in rig.pt.calls


def test_selektion_zu_lang(rig):
    rig.cfg.max_seconds = 5
    j = wait_state(rig, start(rig), ("fehler",))
    assert j["error"]["code"] == "selektion_zu_lang" and "BounceTrack" not in rig.pt.calls


def test_keine_sprache_erkannt_ist_keine_sackgasse(rig):
    rig.asr.sentences = []
    j = wait_state(rig, start(rig, "b"), ("fehler", "freigabe"))
    assert j["state"] == "fehler" and j["error"]["code"] == "keine_sprache_erkannt"


# --- Einsetzen ---------------------------------------------------------------------------------
def test_sessionwechsel_waehrend_der_freigabe_fasst_nichts_an(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.pt.session_name = "Andere"                                   # dort gibt es eine gleichnamige Spur
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["error"]["code"] == "session_gewechselt" and j["error"]["session_changed"] is False
    assert "ImportAudioToClipList" not in rig.pt.calls and rig.pt.order == ["OTon", "Musik"]


def test_spur_umbenannt_fasst_nichts_an(rig):
    rig.vc.block = threading.Event()
    jid = start(rig); wait_state(rig, jid, ("umwandlung",))
    rig.pt.tracks["Interview"] = rig.pt.tracks.pop("OTon"); rig.pt.order[0] = "Interview"; rig.pt.selected = ["Interview"]
    rig.vc.block.set()
    j = wait_state(rig, jid, ("fertig", "fehler"))
    assert j["error"]["code"] == "spur_fehlt" and "ImportAudioToClipList" not in rig.pt.calls


def test_unerwartete_ausnahme_beim_einsetzen_raeumt_spur_ab_und_meldet_ehrlich(rig):
    rig.pt.raise_on["SpotClipsByID"] = KeyError("unerwartetes Antwortformat")
    j = wait_state(rig, start(rig), ("fertig", "fehler")); rig.jobs.wait()
    assert j["error"]["code"] == "einsetzen_fehlgeschlagen" and j["error"]["session_changed"] is True
    assert rig.pt.order == ["OTon", "Musik"] and len(rig.pt.clip_list) == 2          # Spur weg, Clips bleiben (Datei und Teilclip ohne Überhang) – und werden genannt
    assert "Clipliste" in j["error"]["message"] and "nicht verändert" not in j["error"]["message"].replace("Auf den Spuren wurde nichts verändert", "")


def test_fehlertexte_der_echten_klasse():
    from mock_pt import MockProTools
    p = MockProTools(); p.version = 2024
    with pytest.raises(errors.TiongError) as e: p.context()
    assert e.value.code == "pt_zu_alt"
    p = MockProTools(); p.tracks["OTon"]["type"] = "TT_Midi"
    with pytest.raises(errors.TiongError) as e: p.context()
    assert e.value.code == "keine_audiospur" and "Bitte" in e.value.message


# --- Zustände und Ereignisse -------------------------------------------------------------------
def test_abbruch_nach_ende_wird_abgelehnt(rig):
    jid = start(rig); wait_state(rig, jid, ("fertig",)); rig.jobs.wait()
    r = rig.client.post(f"/v1/jobs/{jid}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "nicht_aktiv"


def test_ereignisstrom_live_endet_erst_mit_endereignis(rig):
    rig.vc.block = threading.Event()
    jid = start(rig); wait_state(rig, jid, ("umwandlung",))
    threading.Timer(0.3, rig.vc.block.set).start()
    events = [json.loads(l[6:]) for l in rig.client.get(f"/v1/jobs/{jid}/events").text.splitlines() if l.startswith("data: ")]
    last = events[-1]
    assert last["final"] is True and last["state"] == "fertig" and last["result"]["verified"] is True and last["summary"].startswith("Fertig.")
    assert [e for e in events if e.get("final")] == [last]
    assert all({"step", "steps", "elapsed_s", "state_text"} <= set(e) for e in events) and events[0]["steps"] == 3
    assert len(events) < 40                                          # Fortschritt ist gedrosselt


# --- Zugang ------------------------------------------------------------------------------------
def test_leeres_oder_kurzes_token_oeffnet_nichts(cfg):
    from tiong.api import create_app, new_token
    from mock_pt import MockProTools
    with pytest.raises(ValueError):
        create_app(cfg, MockProTools(), None, None, None, token="kurz", mcp_token=MCP_TOKEN)
    (cfg.support_dir / "api-token").write_text("")                   # Rest eines Absturzes
    t = new_token(cfg)
    f = cfg.support_dir / "api-token"
    assert len(t) >= 32 and f.read_text() == t and stat.S_IMODE(f.stat().st_mode) == 0o600 and new_token(cfg) != t


def test_token_mit_sonderzeichen_ist_401_nicht_500(rig):
    from fastapi.testclient import TestClient
    c = TestClient(rig.app)
    assert c.get("/v1/status", headers={"X-Tiong-Token": b"\xe4\xf6"}).status_code == 401
    assert c.get("/v1/status", headers={"X-Tiong-Token": ""}).status_code == 401


def test_eingabefehler_sind_deutsch_und_einheitlich(rig):
    r = rig.client.post("/v1/jobs", json={"mode": "c"})
    e = r.json()["error"]
    assert r.status_code == 422 and e["code"] == "eingabe_ungueltig" and "„mode“" in e["message"] and "mode" in e["fields"]
    e = rig.client.post("/v1/jobs", json={"mode": "a"}).json()["error"]          # Verfremden ohne Ersatzstimme
    assert e["code"] == "eingabe_ungueltig" and "Ersatzstimme" in e["message"]
    r = rig.client.get("/v1/gibtsnicht")
    assert r.status_code == 404 and r.json()["error"]["code"] == "unbekannt" and "gibt es" in r.json()["error"]["message"]
    assert rig.client.delete("/v1/status").json()["error"]["code"] == "methode_falsch"


# --- MCP ---------------------------------------------------------------------------------------
def test_mcp_rolle_nur_wenn_eingeschaltet_und_wortlaut_nur_in_stufe_inhalte(rig):
    mcp = {"X-Tiong-Token": MCP_TOKEN}
    assert rig.client.get("/v1/status", headers=mcp).json()["error"]["code"] == "mcp_aus"
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    assert rig.client.get("/v1/status", headers=mcp).status_code == 200
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    assert rig.client.get(f"/v1/jobs/{jid}/transcript", headers=mcp).json()["error"]["code"] == "stufe_inhalte_noetig"
    assert rig.client.put(f"/v1/jobs/{jid}/transcript", headers=mcp, json={"segments": ["x", "y"]}).status_code == 403
    assert rig.client.get("/v1/settings/pronunciation", headers=mcp).status_code == 403
    r = rig.client.put("/v1/settings/mcp", headers=mcp, json={"enabled": True, "level": "inhalte", "content_warning_acknowledged": True})
    assert r.json()["error"]["code"] == "nur_in_tiong" and rig.client.get("/v1/settings/mcp").json()["level"] == "steuerung"
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "level": "inhalte", "content_warning_acknowledged": True})
    t = rig.client.get(f"/v1/jobs/{jid}/transcript", headers=mcp).json()
    assert t["segments"][1]["session_start_s"] == 17.0 and t["next_actions"]
    rig.client.post(f"/v1/jobs/{jid}/cancel")


def test_manipulierte_einstellungsdatei_schaltet_mcp_nicht_ein(cfg):
    from tiong.settings import Settings
    cfg.settings_file.parent.mkdir(parents=True, exist_ok=True)
    for raw in ('{"mcp_enabled": "ja", "mcp_level": "inhalte"}', '{"mcp_enabled": true, "mcp_level": "alles"}', '[1]', '{"mcp_enabled": 1}'):
        cfg.settings_file.write_text(raw)
        s = Settings(cfg.settings_file, cfg.audit_log)
        assert s.data["mcp_enabled"] is False and s.data["mcp_level"] == "steuerung"
    cfg.settings_file.write_text('{"mcp_enabled": true, "mcp_level": "inhalte"}')      # gültig, aber nie unbemerkt
    Settings(cfg.settings_file, cfg.audit_log)
    assert "Dienst gestartet, MCP ist eingeschaltet (Stufe inhalte)" in cfg.audit_log.read_text()


def test_einstellungen_nur_fuer_den_benutzer_lesbar(rig):
    rig.client.put("/v1/settings/pronunciation", json={"entries": {"Müller": "Müla"}})
    assert stat.S_IMODE(rig.cfg.settings_file.stat().st_mode) == 0o600
    assert rig.client.put("/v1/settings/pronunciation", json={"entries": {str(i): "x" for i in range(501)}}).status_code == 400


# --- WAV ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("sub", ["PCM_16", "PCM_24", "PCM_32", "FLOAT"])
def test_abgeschnittene_wav_wird_auf_ganze_frames_gekuerzt(tmp_path, sub):
    x = np.linspace(-0.9, 0.9, 2000).reshape(1000, 2)
    wavio.write(tmp_path / "a.wav", x, 48000, sub)
    raw = (tmp_path / "a.wav").read_bytes()
    (tmp_path / "b.wav").write_bytes(raw[:-5])
    y, sr, s = wavio.read(tmp_path / "b.wav")
    assert s == sub and y.shape[1] == 2 and y.shape[0] in (997, 998, 999)
    assert np.max(np.abs(y - x[:len(y)])) < 1e-4
    assert np.array_equal(wavio.read(tmp_path / "a.wav")[0], wavio.quantize(x, sub))


# --- Spracherkennung als Kindprozess -------------------------------------------------------------
def _fake_whisper(tmp_path, body):
    b = tmp_path / "whisper-fake"; b.write_text("#!/bin/sh\n" + body); b.chmod(0o755)
    (tmp_path / "modell.bin").write_text("x")
    from tiong.engines.whisper_cpp import WhisperCpp
    return WhisperCpp(b, tmp_path / "modell.bin")


def test_whisper_ohne_dateien_audio_rein_text_raus(tmp_path):
    w = _fake_whisper(tmp_path, 'n=$(wc -c)\necho "progress = 50%" >&2\n'
                      'echo "{\\"transcription\\": [{\\"offsets\\": {\\"from\\": 0, \\"to\\": 1500}, \\"text\\": \\" Bytes $n\\"}]}"\n')
    davor = set(tmp_path.rglob("*"))
    segs = w.transcribe(np.zeros(16000, np.float32), lambda p: None, lambda: False)
    assert segs[0].text.split() == ["Bytes", "32044"] and segs[0].end == 1.5      # 1 s Audio kam als WAV über stdin an
    assert set(tmp_path.rglob("*")) == davor                                       # keine Datei entstanden


def test_whisper_abbruch_und_dienstende_beenden_den_kindprozess(tmp_path):
    from tiong.engines import whisper_cpp
    w = _fake_whisper(tmp_path, f"echo $$ > {tmp_path}/pid\ncat > /dev/null\nsleep 60\n")
    box = {}
    t = threading.Thread(target=lambda: box.update(err=pytest.raises(errors.TiongError, w.transcribe, np.zeros(1600, np.float32), lambda p: None, lambda: False)))
    t.start()
    for _ in range(100):
        if (tmp_path / "pid").exists() and (tmp_path / "pid").read_text().strip(): break
        time.sleep(0.05)
    pid = int((tmp_path / "pid").read_text())
    whisper_cpp.kill_all()                                           # das tut der Dienst beim Beenden
    t.join(10)
    assert not t.is_alive() and box["err"].value.code == "erkennung_fehlgeschlagen"
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# --- Netzsperre: vom Betriebssystem erzwungen ------------------------------------------------------
PROBE = r"""
import _socket, ctypes, json, os, socket, subprocess, sys
port = int(sys.argv[1])
def c(addr, fam=socket.AF_INET, typ=socket.SOCK_STREAM):
    s = _socket.socket(fam, typ); s.settimeout(1.5)
    try: return s.connect_ex(addr)
    except OSError as e: return e.errno
    finally: s.close()
libc = ctypes.CDLL("/usr/lib/libSystem.dylib", use_errno=True)
class SA(ctypes.Structure):
    _fields_ = [("len", ctypes.c_uint8), ("fam", ctypes.c_uint8), ("port", ctypes.c_uint16), ("addr", ctypes.c_uint8 * 4), ("zero", ctypes.c_char * 8)]
fd = libc.socket(2, 1, 0)
rc = libc.connect(fd, ctypes.byref(SA(16, 2, socket.htons(80), (ctypes.c_uint8 * 4)(192, 0, 2, 1))), 16)
out = {"sandboxed": libc.sandbox_check(os.getpid(), None, 0), "loopback": c(("127.0.0.1", port)), "aussen_nativ": c(("192.0.2.1", 80)),
       "lan_nativ": c(("10.255.255.1", 80)), "ctypes": (rc, ctypes.get_errno()), "ipv6": c(("2001:db8::1", 80), socket.AF_INET6)}
try: _socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.0.2.1", 9)); out["udp"] = 0
except OSError as e: out["udp"] = e.errno
try: socket.getaddrinfo("example.com", 80); out["dns"] = 0
except OSError: out["dns"] = 1
kind = "import _socket,sys\ns=_socket.socket(); s.settimeout(1.5)\nprint(s.connect_ex(('192.0.2.1',80)), s.connect_ex(('127.0.0.1',%d)))" % port
out["kind"] = subprocess.run([sys.executable, "-c", kind], capture_output=True, text=True).stdout.split()
print(json.dumps(out))
"""
EPERM = 1


def test_loopback_sandbox_sperrt_auch_nativen_code_und_kindprozesse():
    """Die Sperre, unter der der Dienst läuft: _socket, ctypes/libc, UDP, DNS und Kindprozesse kommen nicht hinaus.

    Ziele sind reservierte Dokumentationsadressen (RFC 5737/3849); es entsteht kein echter Verkehr.
    """
    import socket
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(2); port = srv.getsockname()[1]
    r = subprocess.run(netguard.sandbox_argv(port) + [sys.executable, "-c", PROBE, str(port)], capture_output=True, text=True, timeout=30)
    srv.close()
    o = json.loads(r.stdout)
    assert o["sandboxed"] == 1 and o["loopback"] == 0
    assert o["aussen_nativ"] == EPERM and o["lan_nativ"] == EPERM and o["ipv6"] == EPERM and o["udp"] == EPERM and o["dns"] == 1
    assert o["ctypes"] == [-1, EPERM]
    assert o["kind"] == [str(EPERM), "0"]                            # Kindprozess erbt die Sperre, Loopback bleibt


def test_dienst_laeuft_nur_in_der_sandbox_und_raeumt_beim_beenden_auf(tmp_path):
    """Echter Start des Dienstes: Er setzt sich selbst in die Sandbox, meldet das, und SIGTERM hinterlässt nichts."""
    import urllib.request
    env = {**os.environ, "TIONG_SUPPORT_DIR": str(tmp_path / "s"), "TIONG_TEMP_DIR": str(tmp_path / "t"), "TIONG_LOG_DIR": str(tmp_path / "l"),
           "TIONG_PARENT_PID": str(os.getpid()), "PYTHONPATH": str(BACKEND)}
    env.pop("TIONG_PORT", None)
    (tmp_path / "t" / "alt").mkdir(parents=True); (tmp_path / "t" / "alt" / "quelle.wav").write_text("Rest eines Absturzes")
    p = subprocess.Popen([sys.executable, "-m", "tiong.daemon"], env=env, cwd=BACKEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ep = tmp_path / "s" / "api-endpoint"
        for _ in range(150):
            if ep.exists() and ep.read_text().strip().endswith("}") and (tmp_path / "s" / "api-token").exists(): break
            time.sleep(0.1)
        e = json.loads(ep.read_text()); token = (tmp_path / "s" / "api-token").read_text()
        assert e["port"] not in (0, 48652) and stat.S_IMODE(ep.stat().st_mode) == 0o600
        for _ in range(50):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{e['port']}/v1/status", headers={"X-Tiong-Token": token})
                st = json.loads(urllib.request.urlopen(req, timeout=5).read()); break
            except OSError: time.sleep(0.1)
        assert st["network"]["sandbox"] is True and st["network"]["code"] == "gesperrt"
        assert not (tmp_path / "t" / "alt").exists()                 # Reste werden beim Start entfernt
        (tmp_path / "t").mkdir(exist_ok=True); (tmp_path / "t" / "x.wav").write_text("liegt noch")
        p.send_signal(signal.SIGTERM); p.wait(15)
        assert not (tmp_path / "t").exists() and not (tmp_path / "s" / "api-token").exists() and not ep.exists()
    finally:
        if p.poll() is None: p.kill()


# --- PTSL-Vorkehrungen ----------------------------------------------------
@pytest.mark.parametrize("zustand", ["TS_TransportPlaying", "TS_TransportRecording", "TS_TransportIsStopping"])
def test_laufende_wiedergabe_wird_gemeldet_und_nie_gestoppt(rig, zustand):
    rig.pt.transport = zustand
    j = wait_state(rig, start(rig), ("fertig", "fehler"))
    assert j["error"]["code"] == "wiedergabe_laeuft" and "BounceTrack" not in rig.pt.calls and rig.pt.transport == zustand


def test_wiedergabe_startet_waehrend_der_rechnung(rig):
    """Wer in Pro Tools weiterarbeitet, verliert sein Ergebnis nicht: Tiong wartet mit dem Einsetzen, bis der Transport steht."""
    rig.vc.block = threading.Event()
    jid = start(rig); wait_state(rig, jid, ("umwandlung",))
    rig.pt.transport = "TS_TransportPlaying"; rig.vc.block.set()
    j = wait_state(rig, jid, ("wartet",))
    assert j["can_cancel"] is True and j["step"] == j["steps"] and "Wiedergabe" in j["state_text"]
    assert "ImportAudioToClipList" not in rig.pt.calls
    rig.pt.transport = "TS_TransportStopped"
    j = wait_state(rig, jid, ("fertig", "fehler"))
    assert j["state"] == "fertig" and "ImportAudioToClipList" in rig.pt.calls


def test_warten_auf_die_wiedergabe_laesst_sich_abbrechen(rig):
    rig.vc.block = threading.Event()
    jid = start(rig); wait_state(rig, jid, ("umwandlung",))
    rig.pt.transport = "TS_TransportPlaying"; rig.vc.block.set()
    wait_state(rig, jid, ("wartet",))
    assert rig.client.post(f"/v1/jobs/{jid}/cancel").status_code == 200
    j = wait_state(rig, jid, ("abgebrochen", "fehler", "fertig"))
    assert j["state"] == "abgebrochen" and "ImportAudioToClipList" not in rig.pt.calls


def test_einsetzen_laesst_die_spurauswahl_in_ruhe(rig):
    rig.pt.track_selected = ["Musik"]                          # der Benutzer arbeitet woanders weiter
    j = wait_state(rig, start(rig), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and "SelectTracksByName" not in rig.pt.calls and rig.pt.track_selected == ["Musik"]


def test_shuffle_modus_wird_fuer_das_einsetzen_verlassen_und_wiederhergestellt(rig):
    rig.pt.edit_mode = "EMO_Shuffle"
    j = wait_state(rig, start(rig, placement="replace"), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and rig.pt.edit_mode == "EMO_Shuffle" and rig.pt.calls.count("SetEditMode") == 2


def test_mock_prueft_anfragen_gegen_die_protokolldefinition():
    from google.protobuf import json_format
    from mock_pt import MockProTools
    with pytest.raises(json_format.ParseError):
        MockProTools()._run("CreateNewTracks", {"track_format": "SF_Mono"})          # Tippfehler dieser Art fielen sonst erst live auf


# --- Rechenwerk im eigenen Prozess -----------------------------------------------------------------
def _worker(**kw):
    from tiong.engines.worker import WorkerEngine
    return WorkerEngine("tiong.engines.fake:FakeEngine", kw, 24000)


def _voice():
    from tiong.engines import Voice
    return Voice(id="anna", name="Anna")


def test_rechenprozess_rechnet_und_meldet_fortschritt():
    w = _worker(); seen = []
    x = np.linspace(-1, 1, 2400, dtype=np.float32)
    try:
        y = w.convert(x, _voice(), seen.append, lambda: False)
        assert np.allclose(y, -0.5 * x) and seen and seen[-1] == 1.0
        assert w.speaker_similarity(x, _voice()) == 0.1 and len(w.synthesize("Hallo", _voice(), seen.append, lambda: False)) > 0
        pid = w._proc.pid
        w.convert(x, _voice(), seen.append, lambda: False)
        assert w._proc.pid == pid != os.getpid()                    # derselbe Prozess bleibt für den nächsten Auftrag (Modelle geladen)
    finally:
        w.stop()


def test_abbruch_beendet_den_rechenprozess_sofort():
    w = _worker(delay=30.0); flag = threading.Event()
    threading.Timer(0.8, flag.set).start()
    t0 = time.time()
    with pytest.raises(errors.TiongError) as e:
        w.convert(np.zeros(100, np.float32), _voice(), lambda p: None, flag.is_set)
    assert e.value.code == "abgebrochen" and time.time() - t0 < 5 and w._proc is None
    try:                                                             # danach startet ein frischer Prozess
        assert w.speaker_similarity(np.zeros(10, np.float32), _voice()) == 0.1
    finally:
        w.stop()


def test_absturz_des_rechenprozesses_wird_als_fehler_gemeldet():
    w = _worker(crash=True)
    with pytest.raises(errors.TiongError) as e:
        w.convert(np.zeros(100, np.float32), _voice(), lambda p: None, lambda: False)
    assert e.value.code == "rechenwerk_beendet" and "nicht verändert" in e.value.message
    w.stop()


def test_ausnahme_im_rechenprozess_traegt_keine_einzelheiten_nach_aussen():
    w = _worker(fail=True)
    try:
        with pytest.raises(errors.TiongError) as e:
            w.convert(np.zeros(100, np.float32), _voice(), lambda p: None, lambda: False)
        assert e.value.code == "rechenwerk_fehler" and "geheim" not in e.value.message
    finally:
        w.stop()


def test_dienstende_beendet_rechenprozesse():
    from tiong.engines import worker
    w = _worker(delay=30.0); box = {}
    t = threading.Thread(target=lambda: box.update(e=pytest.raises(errors.TiongError, w.convert, np.zeros(10, np.float32), _voice(), lambda p: None, lambda: False)))
    t.start(); time.sleep(1.5)
    pid = w._proc.pid
    worker.kill_all(); t.join(10)
    assert not t.is_alive() and box["e"].value.code == "rechenwerk_beendet"
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# --- Das Original verlässt das Projekt nicht ----------------------------------------------------------
def test_export_bleibt_im_session_ordner_und_wird_restlos_entfernt(rig):
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    session = rig.pt.root / "Mock"
    ziele = [b["location_info"]["directory"] for n, b in rig.pt.bodies if n == "BounceTrack"]
    assert ziele and all(z.startswith(str(session) + "/.tiong-temp/") for z in ziele)       # Export und Nachmessen nur im Projekt
    importiert = [b["file_list"][0] for n, b in rig.pt.bodies if n == "ImportAudioToClipList"]
    assert importiert[0].startswith(str(session) + "/")
    assert not (session / ".tiong-temp").exists() and temp_leer(rig)                        # nichts bleibt liegen, auch nicht außerhalb
    assert "zwischenordner_ausserhalb" not in {w["code"] for w in j["warnings"]}


def test_session_ordner_nicht_beschreibbar_wird_gemeldet(rig):
    session = rig.pt.root / "Mock"; session.mkdir(parents=True); session.chmod(0o500)
    try:
        j = wait_state(rig, start(rig, "a"), ("fertig", "fehler")); rig.jobs.wait()
    finally:
        session.chmod(0o700)
    assert j["state"] == "fertig" and "zwischenordner_ausserhalb" in {w["code"] for w in j["warnings"]} and temp_leer(rig)
