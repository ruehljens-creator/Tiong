"""Tests: Rechenprozess, MCP-Zugang, Netzsperre, Auftragsende."""
import json, logging, os, pathlib, subprocess, sys, threading, time
import numpy as np, pytest
from conftest import MCP_TOKEN
from test_pruefrunde1 import start, wait_state, _worker, _voice
from tiong import errors, netguard, protools

MCP = {"X-Tiong-Token": MCP_TOKEN}
BACKEND = str(pathlib.Path(__file__).parent.parent)


# --- MCP: Erlaubnisliste, keine Namen, keine Freigabe in der Stufe „Steuerung“ -----------------------------
def test_mcp_steuerung_bekommt_keine_namen_und_darf_nicht_freigeben(rig):
    rig.pt.session_name = "Whistleblower_Mueller"
    rig.pt.tracks["Interview Hr Mueller"] = rig.pt.tracks.pop("OTon"); rig.pt.order[0] = "Interview Hr Mueller"; rig.pt.selected = ["Interview Hr Mueller"]
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    ctx = rig.client.get("/v1/protools/context", headers=MCP).json()
    assert ctx["session_name"] is None and ctx["track_name"] is None and ctx["seconds"] == 7.5
    assert "session_dir" not in rig.client.get("/v1/protools/context").json()            # der Pfad geht an niemanden
    jid = rig.client.post("/v1/jobs", headers=MCP, json={"mode": "b", "voice": "anna"}).json()["id"]
    wait_state(rig, jid, ("freigabe",))
    assert rig.client.post(f"/v1/jobs/{jid}/approve", headers=MCP, json={}).json()["error"]["code"] == "stufe_inhalte_noetig"
    assert rig.client.put("/v1/settings/appearance", headers=MCP, json={"appearance": "standard"}).json()["error"]["code"] == "nicht_ueber_mcp"
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    for path in ("/v1/status", f"/v1/jobs/{jid}", f"/v1/jobs/{jid}/events"):
        text = rig.client.get(path, headers=MCP).text
        assert "Mueller" not in text and "Whistleblower" not in text, path
    assert "(Name verborgen)" in rig.client.get(f"/v1/jobs/{jid}", headers=MCP).json()["summary"]
    assert "Mueller" in rig.client.get(f"/v1/jobs/{jid}").json()["summary"]              # die App selbst sieht alles
    rig.pt.tracks["Interview Hr Mueller"]["type"] = "TT_Midi"                              # auch Fehlertexte nennen keinen Namen
    assert "Mueller" not in rig.client.get("/v1/protools/context", headers=MCP).text


def test_mcp_inhalte_wird_protokolliert_und_darf_freigeben(rig):
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "level": "inhalte", "content_warning_acknowledged": True})
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    assert rig.client.get("/v1/protools/context", headers=MCP).json()["track_name"] == "OTon"
    text = rig.client.get(f"/v1/jobs/{jid}/transcript", headers=MCP).json()["segments"][0]["text"]
    log = rig.cfg.audit_log.read_text(encoding="utf-8")
    assert "MCP, Stufe Inhalte: GET transcript" in log and text not in log               # die Herausgabe steht im Protokoll, der Wortlaut nicht
    assert rig.client.post(f"/v1/jobs/{jid}/approve", headers=MCP, json={}).status_code == 200
    assert "POST approve" in rig.cfg.audit_log.read_text(encoding="utf-8")
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()


# --- Netzsperre: ausprobieren statt fragen ----------------------------------------------------------------
def _in_sandbox(profile, code):
    prefix = [netguard.SANDBOX_EXEC, "-p", profile] if isinstance(profile, str) else profile
    return subprocess.run(prefix + [sys.executable, "-c", f"import sys; sys.path.insert(0, {BACKEND!r})\n" + code],
                          capture_output=True, text=True, timeout=60)


def test_offene_fremde_sandbox_gilt_nicht_als_netzsperre():
    r = _in_sandbox("(version 1)(allow default)", "from tiong import netguard; print(netguard.in_sandbox(), netguard.sandboxed())")
    assert r.stdout.split() == ["True", "False"], r.stderr
    r = _in_sandbox(netguard.sandbox_argv(netguard.free_port()), "from tiong import netguard; netguard.install(); print(netguard.in_sandbox(), netguard.sandboxed())")
    assert r.stdout.split() == ["True", "True"], r.stderr


def test_dienst_startet_nicht_in_offener_sandbox(tmp_path):
    env = {**os.environ, "PYTHONPATH": BACKEND, "TIONG_SUPPORT_DIR": str(tmp_path / "s"), "TIONG_LOG_DIR": str(tmp_path / "l"), "TIONG_TEMP_DIR": str(tmp_path / "t")}
    r = subprocess.run([netguard.SANDBOX_EXEC, "-p", "(version 1)(allow default)", sys.executable, "-m", "tiong.daemon"], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 4 and "Netzsperre" in r.stderr


def test_sandbox_sperrt_abgleich_ordner(tmp_path):
    gesperrt = ["Dropbox", "Dropbox (Firma)", "OneDrive - Firma", "Nextcloud2", "Box Sync", "pCloud Drive", "Library/Mobile Documents",
                "Library/CloudStorage/Dienst", "Library/LaunchAgents"]
    for d in gesperrt + ["ok", "Boxen"]:
        (tmp_path / d).mkdir(parents=True)
    code = f"""
import os
home = {str(tmp_path)!r}
for d in {gesperrt + ["ok"]!r}:
    try: open(os.path.join(home, d, "x.txt"), "w").write("x"); print("offen")
    except OSError: print("gesperrt")
try: open(os.path.join(home, ".zshrc"), "w").write("x"); print("offen")
except OSError: print("gesperrt")
"""
    r = _in_sandbox(netguard.sandbox_argv(netguard.free_port(), home=str(tmp_path)), code)
    assert r.stdout.split() == ["gesperrt"] * len(gesperrt) + ["offen", "gesperrt"], (r.stdout, r.stderr)


def test_sandbox_laesst_nur_ipv4_tcp_zu_api_und_pro_tools():
    """Auch IPv6 zum eigenen Rechner, UDP und andere Ports sind zu – und fe80::1 auf jeder Schnittstelle (dort säße der Router)."""
    import socket
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(2); port = srv.getsockname()[1]
    other = socket.socket(); other.bind(("127.0.0.1", 0)); other.listen(2)
    code = f"""
import socket
def c(fam, typ, addr):
    s = socket.socket(fam, typ); s.settimeout(1)
    try: s.connect(addr); return "ok"
    except PermissionError: return "gesperrt"
    except OSError as e: return "offen"
    finally: s.close()
print(c(socket.AF_INET, socket.SOCK_STREAM, ("127.0.0.1", {port})), c(socket.AF_INET, socket.SOCK_STREAM, ("127.0.0.1", {other.getsockname()[1]})),
      c(socket.AF_INET, socket.SOCK_DGRAM, ("127.0.0.1", {port})), c(socket.AF_INET6, socket.SOCK_STREAM, ("::1", {port}, 0, 0)))
print(*[c(socket.AF_INET6, socket.SOCK_DGRAM, ("fe80::1", {port}, 0, i)) for i, n in socket.if_nameindex() if not n.startswith("lo")])
"""
    r = _in_sandbox(netguard.sandbox_argv(port), code)
    a, b = r.stdout.strip().splitlines()
    assert a.split() == ["ok", "gesperrt", "gesperrt", "gesperrt"] and set(b.split()) == {"gesperrt"}, (r.stdout, r.stderr)


def test_aus_der_sandbox_laesst_sich_kein_programm_ueber_launchservices_starten(tmp_path):
    """Ein über „open“ gestartetes Programm liefe außerhalb der Sperre. Geprüft mit einer Datei, die sonst der Texteditor öffnen würde."""
    f = tmp_path / "probe.tiong-gibts-nicht"; f.write_text("x")
    r = subprocess.run(netguard.sandbox_argv(netguard.free_port()) + ["/usr/bin/open", "-g", "-a", "TextEdit", str(f)], capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "LSOpen" in r.stderr, (r.returncode, r.stderr)


def test_kein_speicherabbild():
    w = _worker(); w.core_limit = lambda: w._call("core_limit", ())
    try:
        assert w.core_limit() == 0                           # im Rechenprozess wirklich ausgelesen
    finally:
        w.stop()
    # Der Dienst setzt das Limit vor dem Sandbox-Eintritt; geprüft wird die Reihenfolge im Quelltext.
    src = pathlib.Path(BACKEND, "tiong/daemon.py").read_text()
    assert 0 < src.index("setrlimit(resource.RLIMIT_CORE, (0, 0))") < src.index("netguard.enter_sandbox(")


# --- Rechenprozess ------------------------------------------------------------------------------------------
def test_verbindungsversuch_im_rechenprozess_wird_dem_dienst_gemeldet():
    netguard.clear_violations()
    w = _worker(dial=True)
    try:
        w.speaker_similarity(np.zeros(10, np.float32), _voice())
        v = netguard.violations()
        assert v and v[-1]["target"] == "192.0.2.1"
    finally:
        w.stop(); netguard.clear_violations()


def test_rechenwerk_das_sich_nicht_aufbauen_laesst_wird_richtig_benannt(caplog):
    w = _worker(broken=True)
    with caplog.at_level(logging.ERROR), pytest.raises(errors.TiongError) as e:
        w.convert(np.zeros(10, np.float32), _voice(), lambda p: None, lambda: False)
    assert e.value.code == "rechenwerk_startet_nicht" and "Arbeitsspeicher" not in e.value.message
    assert "ImportError bei fake.py" in caplog.text and "Bibliothek fehlt" not in caplog.text       # Fundstelle ja, Text der Ausnahme nein
    w.stop()


def test_fehler_im_rechenprozess_steht_mit_fundstelle_im_protokoll(caplog):
    w = _worker(fail=True)
    try:
        with caplog.at_level(logging.ERROR), pytest.raises(errors.TiongError):
            w.convert(np.zeros(10, np.float32), _voice(), lambda p: None, lambda: False)
        assert "ValueError bei fake.py" in caplog.text and "geheim" not in caplog.text
    finally:
        w.stop()


def test_sprecherpruefung_ist_abbrechbar_und_hat_ein_zeitlimit():
    w = _worker(sim_delay=30.0); flag = threading.Event()
    threading.Timer(0.8, flag.set).start(); t0 = time.time()
    with pytest.raises(errors.TiongError) as e:
        w.speaker_similarity(np.zeros(10, np.float32), _voice(), flag.is_set)
    assert e.value.code == "abgebrochen" and time.time() - t0 < 6
    t0 = time.time()
    with pytest.raises(errors.TiongError) as e:
        w._call("speaker_similarity", (np.zeros(10, np.float32), _voice()), limit_s=1.0)
    assert e.value.code == "rechenwerk_haengt" and time.time() - t0 < 8 and w._proc is None


def test_rechenprozess_endet_nach_leerlauf():
    from tiong.engines.worker import WorkerEngine
    w = WorkerEngine("tiong.engines.fake:FakeEngine", {}, 24000, idle_s=0.5)
    w.speaker_similarity(np.zeros(10, np.float32), _voice()); pid = w._proc.pid
    time.sleep(1.5)
    assert w._proc is None
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert w.speaker_similarity(np.zeros(10, np.float32), _voice()) == 0.1               # der nächste Auftrag startet einen neuen
    w.stop()


def test_abbruch_waehrend_der_sprecherpruefung_im_auftrag(rig):
    from tiong.engines.worker import WorkerEngine
    w = WorkerEngine("tiong.engines.fake:FakeEngine", {"sim_delay": 30.0}, 24000)
    rig.jobs.vc = w
    try:
        jid = start(rig, "a"); wait_state(rig, jid, ("umwandlung",)); time.sleep(1.0)
        t0 = time.time(); rig.client.post(f"/v1/jobs/{jid}/cancel")
        assert wait_state(rig, jid, ("abgebrochen", "fehler", "fertig"))["state"] == "abgebrochen" and time.time() - t0 < 6
    finally:
        w.stop()


# --- Auftrag --------------------------------------------------------------------------------------------------
def test_nach_der_freigabe_aendert_niemand_mehr_den_text(rig):
    gate = threading.Event(); orig = rig.jobs._step
    def slow(job, state, progress):                                  # hält den Auftrag zwischen Freigabe und Synthese an
        if state == "synthese": gate.wait(5)
        return orig(job, state, progress)
    rig.jobs._step = slow
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.client.put(f"/v1/jobs/{jid}/transcript", json={"segments": ["Freigegebener Text.", ""]})
    assert rig.client.post(f"/v1/jobs/{jid}/approve", json={}).status_code == 200
    assert rig.client.put(f"/v1/jobs/{jid}/transcript", json={"segments": ["Untergeschoben.", "x"]}).status_code == 409
    assert rig.client.post(f"/v1/jobs/{jid}/approve", json={}).status_code == 409
    gate.set(); wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert rig.tts.texts == ["Freigegebener Text."]


def test_weg_a_mit_fehlender_haelfte_wird_nicht_mit_stille_kaschiert(rig):
    rig.vc.result = lambda mono: (-0.5 * mono[:len(mono) // 2]).astype(np.float32)
    j = wait_state(rig, rig.client.post("/v1/jobs", json={"mode": "a", "voice": "anna", "placement": "replace"}).json()["id"], ("fertig", "fehler"))
    assert j["state"] == "fehler" and j["error"]["code"] == "umwandlung_fehlgeschlagen" and "ImportAudioToClipList" not in rig.pt.calls


def test_zu_kurz_fuer_den_stimmvergleich_wird_gesagt(rig):
    rig.vc.similarity = -1.0
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler"))
    assert j["state"] == "fertig" and "stimmvergleich_nicht_moeglich" in {w["code"] for w in j["warnings"]}


def test_dienstende_waehrend_des_einsetzens_wartet_auf_pro_tools(rig):
    seen = []
    def hook(name):
        if name == "CreateNewTracks":
            seen.append(rig.jobs.current.state); time.sleep(1.0)
    rig.pt.hook = hook
    jid = start(rig, "a")
    while not seen: time.sleep(0.02)
    rig.jobs.shutdown()                                              # kommt mitten im Einsetzen
    assert seen == ["einsetzen"] and "SpotClipsByID" in rig.pt.calls and not rig.jobs._thread.is_alive()
    assert rig.jobs.current.state == "fertig" and len(rig.pt.tracks["OTon.tiong"]["clips"]) == 1
    assert not (rig.pt.root / "Mock" / ".tiong-temp").exists()


def test_rest_im_session_ordner_wird_beim_naechsten_start_entfernt(rig, cfg):
    from tiong.jobs import JobManager
    rest = rig.pt.root / "Mock" / ".tiong-temp" / "abc"; rest.mkdir(parents=True); (rest / "quelle_OTon.wav").write_bytes(b"x")
    fremd = rig.pt.root / "Mock" / "Audio Files"; fremd.mkdir()
    cfg.support_dir.mkdir(parents=True, exist_ok=True)
    (cfg.support_dir / "session-temp").write_text(str(rest.parent))
    JobManager(cfg, rig.pt, rig.vc, rig.asr, rig.tts, rig.app.state.settings)       # so startet der Dienst nach einem harten Ende
    assert not rest.parent.exists() and fremd.exists() and not (cfg.support_dir / "session-temp").exists()
    (cfg.support_dir / "session-temp").write_text(str(fremd))                         # eine verfälschte Merkdatei löscht nichts Fremdes
    JobManager(cfg, rig.pt, rig.vc, rig.asr, rig.tts, rig.app.state.settings)
    assert fremd.exists()


# --- Pro Tools ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("befehl", ["ImportAudioToClipList", "CreateNewTracks", "SpotClipsByID"])
def test_zeitlimit_beim_einsetzen_gibt_keine_entwarnung(rig, befehl):
    rig.pt.raise_on[befehl] = errors.pt_timeout()
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler"))
    assert j["error"]["code"] == "einsetzen_unklar" and j["error"]["session_changed"] is True
    assert "unberührt" not in j["error"]["message"] and "weiß Tiong nicht" in j["error"]["message"]


def test_nicht_zurueckgestellter_edit_modus_wird_gemeldet(rig):
    rig.pt.edit_mode = "EMO_Shuffle"; n = []
    def hook(name):
        if name == "SetEditMode":
            n.append(1)
            if len(n) == 2: raise errors.pt_timeout()
    rig.pt.hook = hook
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler"))
    assert j["state"] == "fertig" and "edit_modus" in {w["code"] for w in j["warnings"]}


class _Engine:
    def __init__(self, pt): self.pt, self.seen = pt, []
    def ptsl_version(self): self.seen.append(self.pt._timeout); return 2026
    def close(self): pass


def test_versionsabfrage_erbt_nicht_das_zeitlimit_des_letzten_befehls():
    pt = protools.ProTools(); pt._engine = eng = _Engine(pt); pt._timeout = 1260.0
    assert pt._version() == 2026 and eng.seen == [protools.TIMEOUT_S]


def test_verspaetet_gelungene_anmeldung_wird_benutzt_statt_weggeworfen():
    pt = protools.ProTools(); eng = _Engine(pt)
    t = threading.Thread(target=lambda: None); t.start(); t.join()                    # ein Versuch, der inzwischen fertig ist
    pt._connecting, pt._connect_box = t, {"engine": eng}
    assert pt._connect() is eng and pt._connecting is None


# --- Auslieferung -----------------------------------------------------------------------------------------------
def test_lock_datei_deckt_genau_die_geladenen_pakete():
    code = """
import sys, importlib.metadata as md
from tiong import netguard; netguard.install()
import tiong.daemon, tiong.api, tiong.engines.chatterbox, tiong.engines.worker, onnxruntime, tokenizers, scipy.signal, ptsl, uvicorn, grpc
import uvicorn.protocols.http.h11_impl, uvicorn.lifespan.on, uvicorn.loops.asyncio
pk = md.packages_distributions()
print(" ".join(sorted({d.lower().replace("_", "-") for m in sys.modules for d in pk.get(m.split(".")[0], [])})))
print(" ".join(sorted(m for m in sys.modules if "." not in m)))
"""
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {BACKEND!r})\n" + code], capture_output=True, text=True, timeout=120)
    loaded, modules = (set(line.split()) for line in r.stdout.strip().splitlines())
    locked = {l.split("==")[0] for l in pathlib.Path(BACKEND, "requirements.lock").read_text().splitlines() if "==" in l and not l.startswith((" ", "#"))}
    assert loaded == locked, (loaded - locked, locked - loaded)
    # Pakete, die Verbindungen aufbauen könnten, werden nicht einmal geladen. opentelemetry ist nur die leere Schnittstelle (ohne SDK und Exporter).
    assert not modules & {"huggingface_hub", "httpx", "requests", "urllib3", "certifi", "hf_xet", "tqdm", "fsspec"}
    assert not any(m.startswith("opentelemetry.sdk") or m.startswith("opentelemetry.exporter") for m in r.stdout.split())


# --- Stimmen und Vorhören ---------------------------------------------------------------------------------------
def test_hoerprobe_kommt_nur_aus_dem_stimmen_ordner(rig):
    r = rig.client.get("/v1/voices/anna/preview")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == (rig.cfg.voices_dir / "anna.wav").read_bytes()
    for bad in ("..%2F..%2Fsettings", "gibtsnicht", "anna.wav"):
        assert rig.client.get(f"/v1/voices/{bad}/preview").status_code == 404
    v = rig.client.get("/v1/voices").json()["voices"][0]
    assert v["preview"] == "/v1/voices/anna/preview" and "path" not in v


def test_ausgelieferte_stimmen_sind_vollstaendig_und_geordnet():
    from tiong import voices, wavio
    vs = voices.list_voices(pathlib.Path(BACKEND).parent / "voices")
    # 24 Stimmen, nur nach Geschlecht benannt: erst weiblich, dann männlich, jeweils 1 bis 12.
    assert [v.name for v in vs] == [f"Weiblich {i}" for i in range(1, 13)] + [f"Männlich {i}" for i in range(1, 13)]
    assert [v.gender for v in vs] == ["w"] * 12 + ["m"] * 12 and not any(v.age for v in vs)
    import numpy as np
    for v in vs:
        x, sr, _ = wavio.read(v.path)
        assert sr == 24000 and x.shape[1] == 1 and 5 <= len(x) / sr <= 10.0 and v.origin and v.description      # Länge passt zum Modell, Herkunft belegt
        assert np.max(np.abs(x)) <= 10 ** (-3 / 20) + 1e-3                                                    # nicht übersteuert
