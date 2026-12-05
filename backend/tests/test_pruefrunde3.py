"""Tests: Zwischenordner, Stimmen-Ordner, Freigabefrist, Wörterbuch, Dokumente, Dienstende."""
import json, os, pathlib, subprocess, sys, time
from conftest import MCP_TOKEN
from test_pruefrunde1 import start, wait_state
from tiong import daemon, netguard

MCP = {"X-Tiong-Token": MCP_TOKEN}


def test_handbuch_und_lizenzen_kommen_aus_dem_dienst(rig):
    ids = [d["id"] for d in rig.client.get("/v1/docs").json()["docs"]]
    assert ids == ["handbuch", "lizenzen", "lizenztexte"]
    hb = rig.client.get("/v1/docs/handbuch").json()
    assert hb["title"] == "Handbuch" and "Technische Beschreibung" in hb["markdown"]
    assert "CC0" in rig.client.get("/v1/docs/lizenzen").json()["markdown"]
    assert len(rig.client.get("/v1/docs/lizenztexte").json()["markdown"]) > 50_000
    for bad in ("..%2Fapi", "gibtsnicht", "handbuch.md"):
        assert rig.client.get(f"/v1/docs/{bad}").status_code == 404
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    assert rig.client.get("/v1/docs/handbuch", headers=MCP).status_code == 200              # das Handbuch darf auch die Sprachbedienung lesen


def test_stimmen_ordner_folgt_keinen_verweisen(rig, tmp_path):
    secret = tmp_path / "original.wav"; secret.write_bytes((rig.cfg.voices_dir / "anna.wav").read_bytes())
    os.symlink(secret, rig.cfg.voices_dir / "fremd.wav")
    (rig.cfg.voices_dir / "mit leerzeichen.wav").write_bytes(secret.read_bytes())
    (rig.cfg.voices_dir / "kaputt.wav").write_bytes(b"kein Ton")
    ids = [v["id"] for v in rig.client.get("/v1/voices").json()["voices"]]
    assert "fremd" not in ids and "mit leerzeichen" not in ids
    assert rig.client.get("/v1/voices/fremd/preview").status_code == 404
    assert rig.client.get("/v1/voices/kaputt/preview").json()["error"]["code"] == "hoerprobe_ungueltig"


def test_zwischenordner_als_verweis_lenkt_den_export_nicht_um(rig, tmp_path):
    session = rig.pt.root / "Mock"; session.mkdir(parents=True, exist_ok=True)
    draussen = tmp_path / "draussen"; draussen.mkdir()
    os.symlink(draussen, session / ".tiong-temp")
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    ziele = [b["location_info"]["directory"] for n, b in rig.pt.bodies if n == "BounceTrack"]
    assert ziele and all(os.path.realpath(z).startswith(os.path.realpath(session) + "/.tiong-temp/") for z in ziele)
    assert list(draussen.iterdir()) == [] and not (session / ".tiong-temp").exists()
    assert not (rig.cfg.support_dir / "session-temp").exists()                            # der Pfad der Session bleibt nicht liegen


def test_clip_und_datei_tragen_keinen_spurnamen(rig):
    rig.pt.tracks["Interview Hr Mueller"] = rig.pt.tracks.pop("OTon"); rig.pt.order[0] = "Interview Hr Mueller"; rig.pt.selected = ["Interview Hr Mueller"]
    j = wait_state(rig, start(rig, "a"), ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    importe = json.dumps([b for n, b in rig.pt.bodies if n in ("Import", "ImportAudioToClipList", "SpotClipsByID")])
    assert "Tiong_" in importe and "Mueller" not in importe


def test_freigabefrist_ist_sichtbar_und_verlaengert_sich_beim_bearbeiten(rig):
    rig.cfg.approval_timeout_s = 3.0
    jid = start(rig, "b"); j = wait_state(rig, jid, ("freigabe",))
    assert 0 < j["approval_remaining_s"] <= 3
    time.sleep(2.0)
    texte = [s["text"] for s in rig.client.get(f"/v1/jobs/{jid}/transcript").json()["segments"]]
    assert rig.client.put(f"/v1/jobs/{jid}/transcript", json={"segments": texte}).status_code == 200      # wer am Text arbeitet, verliert ihn nicht
    time.sleep(2.0)
    assert rig.client.get(f"/v1/jobs/{jid}").json()["state"] == "freigabe"
    assert wait_state(rig, jid, ("fehler",))["error"]["code"] == "freigabe_abgelaufen"
    assert rig.client.get(f"/v1/jobs/{jid}").json()["approval_remaining_s"] is None


def test_freigegebener_text_enthaelt_keine_tabulatoren_oder_umbrueche(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.client.put(f"/v1/jobs/{jid}/transcript", json={"segments": ["Eins\tzwei\n\ndrei  vier", " fünf\r\n"]})
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    assert rig.jobs.get(jid).approved_text == ["Eins zwei drei vier", "fünf"]
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()


def test_woerterbuch_lehnt_halbe_und_doppelte_eintraege_ab(rig):
    put = lambda e: rig.client.put("/v1/settings/pronunciation", json={"entries": e})
    assert put({" Müller ": " Mülla "}).json()["entries"] == {"Müller": "Mülla"}
    assert put({"Müller": ""}).status_code == 400 and put({"": "Mülla"}).status_code == 400
    assert "mehrfach" in put({"Müller": "a", "müller ": "b"}).json()["error"]["message"]
    assert put({"": "", "Meier": "Maia"}).json()["entries"] == {"Meier": "Maia"}       # leere Zeilen der Oberfläche stören nicht


def test_aufraeumen_loescht_nur_die_eigenen_zugangsdateien(rig, monkeypatch):
    monkeypatch.setattr(daemon, "_cleaned", False)
    token = rig.cfg.support_dir / "api-token"; token.write_text("x")
    rig.cfg.endpoint_file.write_text(json.dumps({"port": 1, "pid": os.getpid() + 1}))     # ein anderer Dienst hat inzwischen übernommen
    daemon._cleanup(rig.cfg, rig.app)
    assert token.exists() and rig.cfg.endpoint_file.exists()
    monkeypatch.setattr(daemon, "_cleaned", False)
    rig.cfg.endpoint_file.write_text(json.dumps({"port": 1, "pid": os.getpid()}))
    daemon._cleanup(rig.cfg, rig.app)
    assert not token.exists() and not rig.cfg.endpoint_file.exists()


def test_sandbox_laesst_nur_den_api_port_lauschen():
    port = netguard.free_port()
    code = (
        "import socket, sys\n"
        "def bind(host, port):\n"
        "    try:\n"
        "        s = socket.socket(); s.bind((host, port)); s.listen(1); s.close(); return 'ok'\n"
        "    except PermissionError: return 'gesperrt'\n"
        "    except OSError as e: return 'fehler'\n"
        f"print(bind('127.0.0.1', {port}), bind('0.0.0.0', 0), bind('0.0.0.0', {port} + 1), bind('127.0.0.1', {port} + 1))\n"
        "from tiong import netguard; print(netguard.network_blocked())\n")
    r = subprocess.run(netguard.sandbox_argv(port) + [sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                       cwd=str(pathlib.Path(__file__).parent.parent))
    assert r.stdout.split() == ["ok", "gesperrt", "gesperrt", "gesperrt", "True"], (r.stdout, r.stderr[-300:])


# --- Favoriten ----------------------------------------------------------
def test_favoriten_werden_gespeichert_und_in_der_stimmenliste_gemeldet(rig):
    assert rig.client.get("/v1/settings/favorites").json() == {"voices": []}
    assert all(v["favorite"] is False for v in rig.client.get("/v1/voices").json()["voices"])
    r = rig.client.put("/v1/settings/favorites", json={"voices": ["anna", "anna", "geloescht"]})
    assert r.status_code == 200 and r.json() == {"voices": ["anna", "geloescht"]}           # Doppelte fallen weg; Unbekannte schaden nicht
    assert {v["id"]: v["favorite"] for v in rig.client.get("/v1/voices").json()["voices"]}["anna"] is True
    saved = json.loads(rig.cfg.settings_file.read_text())
    assert saved["favorite_voices"] == ["anna", "geloescht"] and oct(rig.cfg.settings_file.stat().st_mode & 0o777) == "0o600"
    for bad in (["../anna"], ["mit leerzeichen"], [""], ["x" * 65], ["a"] * 201):
        assert rig.client.put("/v1/settings/favorites", json={"voices": bad}).status_code in (400, 422), bad
    assert rig.client.get("/v1/settings/favorites").json() == {"voices": ["anna", "geloescht"]}   # ungültige Eingabe ändert nichts
    rig.client.put("/v1/settings/favorites", json={"voices": []})
    assert rig.client.get("/v1/settings/favorites").json() == {"voices": []}


def test_favoriten_aus_beschaedigter_datei_werden_bereinigt(tmp_path):
    from tiong.settings import Settings
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"favorite_voices": ["gut", "../boese", 5, "gut", None]}))
    assert Settings(f, tmp_path / "audit.log").data["favorite_voices"] == ["gut"]
    f.write_text(json.dumps({"favorite_voices": "kein Feld"}))
    assert Settings(f, tmp_path / "audit.log").data["favorite_voices"] == []


def test_mcp_darf_favoriten_lesen_aber_nicht_aendern(rig):
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    assert rig.client.get("/v1/settings/favorites", headers=MCP).status_code == 200
    assert rig.client.put("/v1/settings/favorites", headers=MCP, json={"voices": ["anna"]}).status_code == 403


# --- Debugprotokoll: nur die letzte Stunde, nie Wortlaut oder Spurnamen ------------------------------------------------------
def test_debugprotokoll_haelt_nur_die_letzte_stunde(tmp_path):
    import os, time as _t
    from tiong import debuglog
    alt, frisch, laufend = tmp_path / "debug.log.2026-12-05_10-00", tmp_path / "debug.log.2026-12-05_10-50", tmp_path / "debug.log"
    for p in (alt, frisch, laufend):
        p.write_text("x\n")
    jetzt = _t.time()
    os.utime(alt, (jetzt - 3700, jetzt - 3700)); os.utime(laufend, (jetzt - 3700, jetzt - 3700)); os.utime(frisch, (jetzt - 600, jetzt - 600))
    debuglog.prune(tmp_path, jetzt)
    assert not alt.exists() and frisch.exists() and laufend.read_text() == ""


def test_debugprotokoll_enthaelt_zeiten_aber_keinen_wortlaut(rig):
    import logging
    from tiong import debuglog
    h = debuglog.LastHourHandler(rig.cfg.log_dir)
    lg = logging.getLogger("tiong"); alt = lg.level; lg.setLevel(logging.DEBUG); lg.addHandler(h)
    try:
        jid = rig.client.post("/v1/jobs", json={"mode": "b", "voice": "anna", "placement": "new_track"}).json()["id"]
        wait_state(rig, jid, ("freigabe",))
        texte = [s["text"] for s in rig.client.get(f"/v1/jobs/{jid}/transcript").json()["segments"]]
        rig.client.post(f"/v1/jobs/{jid}/approve", json={})
        assert wait_state(rig, jid, ("fertig", "fehler"))["state"] == "fertig"; rig.jobs.wait()
    finally:
        lg.removeHandler(h); h.close(); lg.setLevel(alt)
    text = (rig.cfg.log_dir / "debug.log").read_text()
    assert "Tempo " in text and "Abschnitt 1 im Original" in text and "fertig" in text
    assert texte and not any(t and t in text for t in texte) and "OTon" not in text


# --- Klang der Sprachsynthese -----------------------------------------------------------------------------------------------
def test_klangregler_speichern_pruefen_und_an_die_synthese_geben(rig):
    assert rig.client.get("/v1/settings/speech").json() == {"lebendigkeit": 0.5, "ausdruck": 0.5}
    assert rig.client.put("/v1/settings/speech", json={"lebendigkeit": 1.5, "ausdruck": 0.5}).status_code == 422
    assert rig.client.put("/v1/settings/speech", json={"lebendigkeit": 0.2, "ausdruck": 0.8}).json() == {"lebendigkeit": 0.2, "ausdruck": 0.8}
    jid = start(rig, "b", "new_track"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={}); wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert rig.tts.style == {"lebendigkeit": 0.2, "ausdruck": 0.8}


def test_klangregler_zu_temperatur_und_ausdruck():
    from tiong.engines.chatterbox import Chatterbox
    assert Chatterbox.sampling(None) == (0.6, 0.5)
    t, a = Chatterbox.sampling({"lebendigkeit": 0.0, "ausdruck": 1.0}); assert abs(t - 0.3) < 1e-9 and abs(a - 0.7) < 1e-9


def test_klangregler_aus_beschaedigter_datei_fallen_auf_vorgabe(tmp_path):
    from tiong.settings import Settings
    f = tmp_path / "s.json"; f.write_text('{"speech": {"lebendigkeit": "laut", "ausdruck": 0.9}}')
    assert Settings(f, tmp_path / "a.log").data["speech"] == {"lebendigkeit": 0.5, "ausdruck": 0.9}
