import threading, time
import numpy as np, pytest


def start(rig, mode="a", placement="new_track"):
    r = rig.client.post("/v1/jobs", json={"mode": mode, "voice": "anna", "placement": placement})
    assert r.status_code == 202, r.text
    return r.json()["id"]


def wait_state(rig, job_id, states, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = rig.client.get(f"/v1/jobs/{job_id}").json()
        if j["state"] in states: return j
        time.sleep(0.02)
    raise AssertionError(f"Zustand {states} nicht erreicht: {j}")


def temp_leer(rig):
    return not rig.cfg.temp_dir.exists() or not any(rig.cfg.temp_dir.iterdir())


# --- Zugang -------------------------------------------------------------------------------
def test_ohne_token_kein_zugang(rig):
    from fastapi.testclient import TestClient
    assert TestClient(rig.app).get("/v1/status").status_code == 401
    assert rig.client.get("/v1/status", headers={"Origin": "https://boese.example"}).status_code == 403
    assert rig.client.get("/v1/status", headers={"Host": "boese.example"}).status_code == 403


def test_status(rig):
    s = rig.client.get("/v1/status").json()
    assert s["protools"]["reachable"] and (s["mcp"]["enabled"], s["mcp"]["level"]) == (False, "steuerung") and s["job"] is None
    assert s["mcp"]["state_text"] and s["protools"]["state_text"] and s["network"]["state_text"]      # jeder Zustand hat Kennung und Text
    assert set(s["engines"]) == {"stimmumwandlung", "spracherkennung", "sprachsynthese", "freistellen", "editor"}


def test_stimmen_und_wege(rig):
    assert rig.client.get("/v1/voices").json()["voices"] == [{"id": "anna", "name": "Anna", "gender": "w", "age": "", "description": "", "origin": "", "preview": "/v1/voices/anna/preview", "favorite": False}]
    m = rig.client.get("/v1/modes").json()
    assert "Wortwahl" in m["a"]["schuetzt_nicht"] and m["b"]["schuetzt_nicht"]
    assert rig.client.post("/v1/jobs", json={"mode": "a", "voice": "../../etc/passwd"}).status_code == 404


# --- Weg A --------------------------------------------------------------------------------
@pytest.mark.parametrize("ch", [1, 2])
@pytest.mark.parametrize("sr", [44100, 48000, 96000])
def test_weg_a_samplegenau_im_sessionformat(rig, ch, sr):
    from mock_pt import MockProTools
    rig.pt = MockProTools(sample_rate=sr, channels=ch); rig.jobs.pt = rig.pt
    jid = start(rig); j = wait_state(rig, jid, ("fertig", "fehler"))
    assert j["state"] == "fertig", j
    assert j["result"]["deviation_samples"] == 0 and j["result"]["start_sample"] == 720000 and j["result"]["frames"] == 360000
    start_, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start_ == 720000 and data.shape == (360000, ch)
    assert rig.pt.order == ["OTon", "OTon.tiong", "Musik"] and temp_leer(rig)
    assert rig.vc.seen_voice.id == "anna"


def test_weg_a_ersatz_auf_quellspur(rig):
    jid = start(rig, placement="replace"); j = wait_state(rig, jid, ("fertig", "fehler"))
    assert j["state"] == "fertig" and j["result"]["placement"] == "replace" and "OTon.tiong" not in rig.pt.tracks
    assert len(rig.pt.tracks["OTon"]["clips"]) == 2


def test_nur_ein_job_zur_zeit(rig):
    rig.vc.block = threading.Event()
    jid = start(rig)
    r = rig.client.post("/v1/jobs", json={"mode": "a", "voice": "anna"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "job_laeuft"
    rig.vc.block.set(); assert wait_state(rig, jid, ("fertig",))


def test_abbruch_laesst_session_unveraendert_und_raeumt_auf(rig):
    rig.vc.block = threading.Event()
    jid = start(rig); wait_state(rig, jid, ("umwandlung",))
    assert not list(rig.cfg.temp_dir.rglob("*.wav"))                 # die Quelle liegt während des Jobs nur im Arbeitsspeicher
    assert rig.client.post(f"/v1/jobs/{jid}/cancel").status_code == 200
    rig.vc.block.set()
    j = wait_state(rig, jid, ("abgebrochen",))
    rig.jobs.wait()
    assert j["result"] is None and temp_leer(rig)
    assert rig.pt.order == ["OTon", "Musik"] and "ImportAudioToClipList" not in rig.pt.calls


@pytest.mark.parametrize("fail,code", [("BounceTrack", "pt_fehler"), ("ImportAudioToClipList", "pt_fehler"), ("SpotClipsByID", "einsetzen_fehlgeschlagen")])
def test_fehler_in_pro_tools_raeumt_auf(rig, fail, code):
    rig.pt.fail_on = fail
    jid = start(rig); j = wait_state(rig, jid, ("fehler", "fertig")); rig.jobs.wait()
    assert j["state"] == "fehler" and j["error"]["code"] == code and temp_leer(rig) and rig.pt.order == ["OTon", "Musik"]


def test_keine_selektion_meldet_deutsch(rig):
    rig.pt.selection = (10, 10)
    j = wait_state(rig, start(rig), ("fehler",))
    assert j["error"]["code"] == "keine_selektion" and "markiert" in j["error"]["message"]


def test_ereignisstrom(rig):
    jid = start(rig); wait_state(rig, jid, ("fertig",)); rig.jobs.wait()
    body = rig.client.get(f"/v1/jobs/{jid}/events").text
    assert '"state": "export"' in body and '"state": "fertig"' in body and '"final": true' in body


# --- Weg B --------------------------------------------------------------------------------
def test_weg_b_ohne_freigabe_keine_synthese(rig):
    jid = start(rig, "b"); j = wait_state(rig, jid, ("freigabe",))
    assert j["needs_approval"] and rig.tts.texts == []
    time.sleep(0.2); assert rig.tts.texts == [] and "ImportAudioToClipList" not in rig.pt.calls
    rig.client.post(f"/v1/jobs/{jid}/cancel"); wait_state(rig, jid, ("abgebrochen",))


def test_weg_b_bearbeiten_freigeben_einsetzen(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    segs = rig.client.get(f"/v1/jobs/{jid}/transcript").json()["segments"]
    assert [s["text"] for s in segs] == ["Das ist ein Test.", "Am 3. März waren es 12 Leute."] and segs[1]["start"] == 2.0
    r = rig.client.put(f"/v1/jobs/{jid}/transcript", json={"segments": ["Das ist geändert.", segs[1]["text"]]})
    assert r.json()["segments"][0]["text"] == "Das ist geändert."
    assert rig.client.post(f"/v1/jobs/{jid}/approve", json={}).status_code == 200
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    assert rig.tts.texts == ["Das ist geändert.", "Am dritten März waren es zwölf Leute."]     # nur freigegebener, normalisierter Text, je Abschnitt
    assert j["result"]["start_sample"] == 720000 and j["result"]["frames"] == j["result"]["selection_frames"] and j["result"]["deviation_samples"] == 0
    assert rig.pt.tracks["OTon.tiong"]["clips"][0][1].shape[0] == j["result"]["frames"]


def test_weg_b_transkript_und_temp_werden_geloescht(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    assert not list(rig.cfg.temp_dir.rglob("*.json")) and not list(rig.cfg.temp_dir.rglob("erkennung.wav"))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={}); wait_state(rig, jid, ("fertig",)); rig.jobs.wait()
    assert rig.jobs.current.segments is None and temp_leer(rig)
    assert rig.client.get(f"/v1/jobs/{jid}/transcript").status_code == 409
    for f in list(rig.cfg.support_dir.rglob("*")) + list(rig.cfg.log_dir.rglob("*")):       # Wortlaut steht in keiner Datei
        if f.is_file(): assert "Test" not in f.read_text(errors="ignore")


def test_weg_b_abbruch_in_der_freigabe_verwirft_transkript(rig):
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/cancel"); wait_state(rig, jid, ("abgebrochen",)); rig.jobs.wait()
    assert rig.jobs.current.segments is None and temp_leer(rig) and rig.pt.order == ["OTon", "Musik"]


def test_weg_b_zu_langer_text_bleibt_auf_der_laenge_der_stelle(rig):
    rig.tts.spc = 0.11                                               # deutlich längere Synthese
    jid = start(rig, "b", "replace"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and j["result"]["placement"] == "replace" and j["result"]["deviation_samples"] == 0
    assert "tempo_stark_veraendert" in {w["code"] for w in j["warnings"]} and "ausweichspur" not in {w["code"] for w in j["warnings"]}


def test_weg_b_aussprache_woerterbuch(rig):
    rig.client.put("/v1/settings/pronunciation", json={"entries": {"Test": "Tescht"}})
    jid = start(rig, "b"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={}); wait_state(rig, jid, ("fertig",))
    assert rig.tts.texts[0].startswith("Das ist ein Tescht.")


# --- MCP-Schalter und Darstellung ------------------------------------------------------------
def test_mcp_standard_aus_und_einschalten_nur_mit_warnhinweis(rig):
    m = rig.client.get("/v1/settings/mcp").json()
    assert m["enabled"] is False and "noch aus" in m["warning"]["text"] and m["warning"]["confirm_label"]
    r = rig.client.put("/v1/settings/mcp", json={"enabled": True})
    assert r.status_code == 428 and "Achtung" in r.json()["error"]["message"]
    assert rig.client.get("/v1/settings/mcp").json()["enabled"] is False
    assert rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True}).json()["enabled"] is True
    r = rig.client.put("/v1/settings/mcp", json={"enabled": True, "level": "inhalte", "warning_acknowledged": True})
    assert r.status_code == 428 and rig.client.get("/v1/settings/mcp").json()["level"] == "steuerung"
    r = rig.client.put("/v1/settings/mcp", json={"enabled": True, "level": "inhalte", "content_warning_acknowledged": True})
    assert r.json()["level"] == "inhalte"
    assert rig.client.put("/v1/settings/mcp", json={"enabled": False}).json() ["enabled"] is False
    assert rig.client.get("/v1/settings/mcp").json()["level"] == "steuerung"         # Ausschalten setzt die Stufe zurück
    log = rig.cfg.audit_log.read_text()
    assert "MCP eingeschaltet, Stufe steuerung" in log and "Stufe inhalte" in log and "MCP ausgeschaltet" in log


def test_darstellung(rig):
    assert rig.client.get("/v1/settings/appearance").json()["appearance"] == "system"
    assert rig.client.put("/v1/settings/appearance", json={"appearance": "hoher_kontrast"}).json()["appearance"] == "hoher_kontrast"
    assert rig.client.put("/v1/settings/appearance", json={"appearance": "bunt"}).status_code == 400


def test_openapi_beschreibt_alle_endpunkte(rig):
    paths = rig.client.get("/openapi.json").json()["paths"]
    for p in ("/v1/status", "/v1/jobs", "/v1/jobs/{job_id}/approve", "/v1/settings/mcp", "/v1/voices"):
        assert p in paths


def test_weg_b_natuerliche_sprechlaenge(rig):
    rig.tts.spc = 0.11                                               # lange Synthese: Ergebnis länger als die Stelle
    jid = start(rig, "b", "replace"); wait_state(rig, jid, ("freigabe",))
    assert rig.client.post(f"/v1/jobs/{jid}/approve", json={"timing": "gibtsnicht"}).status_code == 422
    rig.client.post(f"/v1/jobs/{jid}/approve", json={"timing": "natuerlich"})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    codes = {w["code"] for w in j["warnings"]}
    assert j["state"] == "fertig" and j["result"]["deviation_samples"] > 0 and "tempo_stark_veraendert" not in codes
    assert {"laenge_weicht_ab", "ausweichspur"} <= codes and j["result"]["placement"] == "new_track"   # nichts überschrieben


def test_weg_b_entgleiste_synthese_wird_nicht_eingesetzt(rig):
    rig.tts.spc = 0.6                                                # wie im echten Fehlerfall: viel zu lange Ausgabe
    jid = start(rig, "b", "replace"); wait_state(rig, jid, ("freigabe",))
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fehler" and j["error"]["code"] == "synthese_entgleist" and rig.pt.order == ["OTon", "Musik"]
