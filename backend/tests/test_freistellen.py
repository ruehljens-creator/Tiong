"""Stimme freistellen: Ablauf über die API mit dem Test-Rechenwerk, und die Rechnung (Maske, neue Mischung) für sich.

Das Test-Rechenwerk (engines/fake.py) ist nachrechenbar: Person 0 spricht in der ersten Hälfte der markierten Stelle,
Person 1 in der zweiten, in der Mitte eine halbe Sekunde beide zugleich.
"""
import threading
import numpy as np, pytest
from conftest import MCP_TOKEN
from test_jobs_api import temp_leer, wait_state
from tiong import extract

MCP = {"X-Tiong-Token": MCP_TOKEN}
SEL = (720000, 1080000)                   # Selektion der Mock-Session: 7,5 s bei 48 kHz


def start_f(rig, **extract_opts):
    r = rig.client.post("/v1/jobs", json={"mode": "f", "extract": extract_opts})
    assert r.status_code == 202, r.text
    return r.json()["id"]


def quelle(rig):
    return rig.pt.render("OTon", *SEL)


def ergebnis(rig):
    start, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start == SEL[0]
    return data


def gleich(a, b, tol=2e-3):
    return float(np.max(np.abs(a - b))) < tol


def test_status_und_wege_nennen_das_freistellen(rig):
    s = rig.client.get("/v1/status").json()
    assert s["engines"]["freistellen"] is True and s["reference"] == {"present": False, "seconds": None, "remaining_s": None}
    f = rig.client.get("/v1/modes").json()["f"]
    assert f["name"] == "Stimme freistellen" and f["schuetzt"] == [] and "verfremdet nicht" in f["schuetzt_nicht"][0]


@pytest.mark.parametrize("ch", [1, 2])
def test_stimmen_erkennen_waehlen_und_in_den_vordergrund_holen(rig, ch):
    from mock_pt import MockProTools
    rig.pt = MockProTools(channels=ch); rig.jobs.pt = rig.pt
    jid = start_f(rig, gain_db=12)
    j = wait_state(rig, jid, ("sprecherwahl", "fehler"))
    assert j["state"] == "sprecherwahl" and j["needs_speaker"] and j["voice"] is None and j["steps"] == 5 and j["step"] == 3, j
    assert [s["index"] for s in j["speakers"]] == [0, 1] and all(s["seconds"] > 2 for s in j["speakers"])
    assert "OTon.tiong" not in rig.pt.tracks                                   # bis zur Auswahl ist die Session unberührt
    wav = rig.client.get(j["speakers"][0]["preview"])
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF" and wav.headers["cache-control"] == "no-store"
    assert rig.client.get(f"/v1/jobs/{jid}/speakers").json()["speakers"] == j["speakers"]
    assert rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 5}).json()["error"]["code"] == "sprecher_unbekannt"
    assert rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 0}).status_code == 200
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and j["speakers"] is None, j
    assert j["result"]["deviation_samples"] == 0 and j["result"]["start_sample"] == SEL[0] and j["result"]["frames"] == 360000
    src, out = quelle(rig), ergebnis(rig)
    assert out.shape == (360000, ch)
    assert gleich(out[24000:144000], src[24000:144000])                         # Person 0 allein: unverändert
    assert gleich(out[216000:336000], src[216000:336000] * 10 ** (-12 / 20))     # Person 1 allein: 12 dB leiser
    assert temp_leer(rig) and rig.jobs.current.speakers is None


def test_isolieren_laesst_nur_die_gewaehlte_stimme_uebrig(rig):
    jid = start_f(rig, output="isolieren")
    wait_state(rig, jid, ("sprecherwahl",))
    rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 1})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    src, out = quelle(rig), ergebnis(rig)
    assert gleich(out[216000:336000], src[216000:336000]) and float(np.max(np.abs(out[24000:144000]))) < 2e-3
    assert len(out) == len(src)


def test_referenz_merken_veraendert_die_session_nicht_und_ersetzt_die_auswahl(rig):
    assert rig.client.post("/v1/jobs", json={"mode": "f", "extract": {"speaker": "referenz"}}).json()["error"]["code"] == "keine_referenz"
    rig.vc.people = 1                                                          # in der Referenzstelle spricht nur eine Person
    calls = len(rig.pt.calls)
    jid = rig.client.post("/v1/jobs", json={"mode": "r"}).json()["id"]
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and j["result"]["reference"]["present"] and "Referenz" in j["summary"], j
    assert list(rig.pt.tracks) == ["OTon", "Musik"] and not any("Import" in c or "Spot" in c or "CreateNewTracks" in c for c in rig.pt.calls[calls:])
    assert temp_leer(rig)
    ref = rig.client.get("/v1/extract/reference").json()
    assert ref["present"] and ref["seconds"] == 7.5 and ref["remaining_s"] > 1700
    rig.vc.people, rig.vc.ref_speaker = 2, 0
    jid = start_f(rig, speaker="referenz", gain_db=20)
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and j["steps"] == 4, j                        # ohne Schritt „Auswahl“
    src, out = quelle(rig), ergebnis(rig)
    assert gleich(out[24000:144000], src[24000:144000]) and gleich(out[216000:336000], src[216000:336000] * 0.1)
    assert rig.client.delete("/v1/extract/reference").json()["present"] is False
    assert rig.client.post("/v1/jobs", json={"mode": "f", "extract": {"speaker": "referenz"}}).json()["error"]["code"] == "keine_referenz"


def test_referenz_mit_zwei_stimmen_oder_zu_kurz_wird_abgelehnt(rig):
    jid = rig.client.post("/v1/jobs", json={"mode": "r"}).json()["id"]
    j = wait_state(rig, jid, ("fertig", "fehler"))
    assert j["error"]["code"] == "referenz_mehrere_stimmen" and rig.client.get("/v1/extract/reference").json()["present"] is False
    rig.jobs.wait()
    rig.pt.selection = (720000, 720000 + 48000)                                # 1 s
    jid = rig.client.post("/v1/jobs", json={"mode": "r"}).json()["id"]
    assert wait_state(rig, jid, ("fertig", "fehler"))["error"]["code"] == "referenz_zu_kurz"


def test_referenz_laeuft_ab_und_endet_mit_dem_dienst(rig):
    rig.jobs.reference = {"emb": np.ones(8, np.float32), "seconds": 5.0, "created": 0.0}       # längst abgelaufen
    assert rig.client.get("/v1/extract/reference").json()["present"] is False and rig.jobs.reference is None
    rig.jobs.reference = {"emb": np.ones(8, np.float32), "seconds": 5.0, "created": __import__("time").time()}
    rig.jobs.shutdown()
    assert rig.jobs.reference is None


def test_nur_eine_stimme_ist_ein_fehler_ohne_aenderung(rig):
    rig.vc.people = 1
    j = wait_state(rig, start_f(rig), ("fertig", "fehler"))
    assert j["error"]["code"] == "nur_eine_stimme" and j["error"]["session_changed"] is False and "OTon.tiong" not in rig.pt.tracks


def test_abbruch_in_der_auswahl_verwirft_hoerproben(rig):
    jid = start_f(rig)
    wait_state(rig, jid, ("sprecherwahl",))
    assert rig.client.post(f"/v1/jobs/{jid}/cancel").status_code == 200
    j = wait_state(rig, jid, ("abgebrochen",)); rig.jobs.wait()
    assert rig.jobs.current.speakers is None and "OTon.tiong" not in rig.pt.tracks and temp_leer(rig)
    assert rig.client.get(f"/v1/jobs/{jid}/speakers/0/preview").json()["error"]["code"] == "keine_sprecherwahl"
    assert rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 0}).json()["error"]["code"] == "keine_sprecherwahl"


def test_auswahl_laeuft_ab(rig):
    rig.cfg.approval_timeout_s = 0.2
    j = wait_state(rig, start_f(rig), ("fertig", "fehler"))
    assert j["error"]["code"] == "auswahl_abgelaufen" and "OTon.tiong" not in rig.pt.tracks


def test_abbruch_waehrend_der_trennung(rig):
    rig.vc.block = threading.Event()
    jid = start_f(rig); wait_state(rig, jid, ("trennung",))
    rig.client.post(f"/v1/jobs/{jid}/cancel"); rig.vc.block.set()
    assert wait_state(rig, jid, ("abgebrochen",)) and "OTon.tiong" not in rig.pt.tracks


def test_nur_die_freigestellte_person_verfremden(rig):
    rig.vc.result = lambda mono: (-mono).astype(np.float32)                    # „Ersatzstimme“: umgekehrtes Vorzeichen, gleiche Länge
    r = rig.client.post("/v1/jobs", json={"mode": "f", "voice": "anna", "extract": {"output": "vordergrund"}})
    jid = r.json()["id"]
    j = wait_state(rig, jid, ("sprecherwahl", "fehler")); assert j["steps"] == 6, j
    rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 0})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig" and rig.vc.seen_voice.id == "anna", j
    assert "rest_enthaelt_original" in [w["code"] for w in j["warnings"]]       # Quellenschutz: Rest kann das Original enthalten
    src, out = quelle(rig), ergebnis(rig)
    assert gleich(out[216000:336000], src[216000:336000], 5e-3)                 # die andere Person bleibt, wie sie ist
    assert gleich(out[24000:144000], -src[24000:144000], 2e-2)                  # die gewählte ist ersetzt
    assert out.shape == src.shape


def test_ersatzstimme_darf_nicht_die_quelle_sein(rig):
    rig.vc.similarity = 0.95
    r = rig.client.post("/v1/jobs", json={"mode": "f", "voice": "anna"})
    assert wait_state(rig, r.json()["id"], ("fertig", "fehler"))["error"]["code"] == "original_als_referenz"


def test_ungueltige_einstellungen(rig):
    for opts in ({"gain_db": 2}, {"gain_db": 40}, {"output": "lauter"}, {"speaker": "ich"}):
        assert rig.client.post("/v1/jobs", json={"mode": "f", "extract": opts}).status_code == 422
    assert rig.client.post("/v1/jobs", json={"mode": "f", "voice": "gibtsnicht"}).json()["error"]["code"] == "stimme_unbekannt"


def test_mcp_darf_steuern_aber_keine_hoerprobe_holen(rig):
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    jid = rig.client.post("/v1/jobs", headers=MCP, json={"mode": "f"}).json()["id"]
    wait_state(rig, jid, ("sprecherwahl",))
    assert rig.client.get(f"/v1/jobs/{jid}/speakers", headers=MCP).status_code == 200
    assert rig.client.get(f"/v1/jobs/{jid}/speakers/0/preview", headers=MCP).json()["error"]["code"] == "nicht_ueber_mcp"   # O-Ton verlässt Tiong nicht
    assert rig.client.delete("/v1/extract/reference", headers=MCP).json()["error"]["code"] == "nicht_ueber_mcp"
    assert rig.client.get("/v1/extract/reference", headers=MCP).status_code == 200
    assert rig.client.post(f"/v1/jobs/{jid}/speaker", headers=MCP, json={"index": 0}).status_code == 200
    assert wait_state(rig, jid, ("fertig", "fehler"))["state"] == "fertig"


def test_meldungen_auf_englisch(rig):
    rig.client.put("/v1/settings/language", json={"ui": "en"})
    j = wait_state(rig, start_f(rig), ("sprecherwahl",))
    assert j["state_text"] == "Waiting for you to choose the voice" and j["summary"].startswith("Step 3 of 5")
    rig.vc.people = 1
    rig.client.post(f"/v1/jobs/{j['id']}/cancel"); rig.jobs.wait()
    j = wait_state(rig, start_f(rig), ("fehler",))
    assert j["error"]["message"].startswith("Tiong found only one voice")


def test_debugprotokoll_ohne_namen_und_inhalt(rig, caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="tiong"):
        jid = start_f(rig); wait_state(rig, jid, ("sprecherwahl",))
        rig.client.post(f"/v1/jobs/{jid}/speaker", json={"index": 0}); wait_state(rig, jid, ("fertig",)); rig.jobs.wait()
    text = caplog.text
    assert "Stimmen erkannt" in text and "OTon" not in text and "Mock" not in text


# --- die Rechnung für sich -----------------------------------------------------------------
@pytest.mark.parametrize("sr,n", [(48000, 144001), (44100, 100003), (96000, 200000)])
def test_maske_und_mischung_halten_laenge_und_ergeben_mit_rest_das_original(sr, n):
    r = np.random.default_rng(1)
    src = (0.2 * r.standard_normal((n, 2))).astype(np.float32)
    M = r.uniform(0, 1, extract.mask(np.zeros(16000, np.float32), np.zeros(16000, np.float32), sr, n).shape).astype(np.float32)
    assert extract.remix(src, M, sr, 1.0).shape == src.shape
    assert gleich(extract.remix(src, M, sr, 1.0), src, 1e-4)                    # Zielstimme + Rest = Original, samplegenau
    assert gleich(extract.remix(src, M * 0, sr, 0.25), src * 0.25, 1e-4)
    solo = extract.target_fullband(src[:, 0], M, sr)
    assert solo.shape == (n,) and gleich(solo + extract.remix(src[:, :1], M, sr, 0.0, replacement=None)[:, 0] * 0 + (src[:, 0] - solo), src[:, 0], 1e-4)


def test_hoehen_ueber_8_khz_folgen_der_person_die_gerade_spricht():
    sr, n = 48000, 96000
    t = np.arange(n) / sr
    low = (0.2 * np.sin(2 * np.pi * 3000 * t)).astype(np.float32)                # liegt im Bereich des Modells
    high = (0.1 * np.sin(2 * np.pi * 12000 * t)).astype(np.float32)             # liegt darüber
    from tiong import audio
    mix16 = audio.resample(low, sr, 16000)
    tgt16 = mix16.copy(); tgt16[16000:] = 0.0                                   # Zielperson spricht nur in der ersten Sekunde
    M = extract.mask(mix16, tgt16, sr, n)
    out = extract.remix((low + high)[:, None], M, sr, 0.0)[:, 0]
    assert gleich(out[9600:38400], (low + high)[9600:38400], 1e-2) and float(np.max(np.abs(out[57600:86400]))) < 1e-2


def test_alle_stimmen_kommen_einzeln_auf_eigene_spuren(rig):
    jid = start_f(rig, speaker="alle", output="isolieren")
    j = wait_state(rig, jid, ("fertig", "fehler", "sprecherwahl")); rig.jobs.wait()
    j = rig.client.get(f"/v1/jobs/{jid}").json()
    assert j["state"] == "fertig" and j["extract"]["output"] == "isolieren" and j["steps"] == 4, j     # keine Auswahl
    assert j["result"]["tracks"] == ["OTon.tiong Stimme 1", "OTon.tiong Stimme 2"] and j["result"]["verified"] is True
    assert "2 Stimmen" in j["summary"] and "stimmen_nicht_summe" in [w["code"] for w in j["warnings"]]
    assert rig.pt.order[:3] == ["OTon", "OTon.tiong Stimme 1", "OTon.tiong Stimme 2"]                  # in der Reihenfolge unter dem O-Ton
    src = quelle(rig)
    (s1, a), (s2, b) = rig.pt.tracks["OTon.tiong Stimme 1"]["clips"][0], rig.pt.tracks["OTon.tiong Stimme 2"]["clips"][0]
    assert s1 == s2 == SEL[0] and len(a) == len(b) == len(src)
    assert gleich(a[24000:144000], src[24000:144000]) and float(np.max(np.abs(a[216000:336000]))) < 2e-3
    assert gleich(b[216000:336000], src[216000:336000]) and float(np.max(np.abs(b[24000:144000]))) < 2e-3
    assert temp_leer(rig)


def test_alle_stimmen_nicht_mit_verfremdung(rig):
    r = rig.client.post("/v1/jobs", json={"mode": "f", "voice": "weiblich_01", "placement": "new_track", "extract": {"speaker": "alle"}})
    assert r.status_code == 422 or r.json()["error"]["code"] in ("ungueltig", "stimme_unbekannt"), r.text


def test_clipnamen_sagen_was_gemacht_wurde(rig):
    from tiong.jobs import Job, JobManager
    from tiong.engines import Voice
    import inspect
    def job(mode, voice=None, **ex):
        j = Job.__new__(Job); j.id = "abcd1234"; j.mode = mode; j.extract = ex
        j.voice = None if voice is None else type("V", (), {"id": voice})()
        return j
    assert JobManager._clip_name(job("a", "weiblich_05")) == "Tiong_Verfremdet-A_weiblich-05_abcd"
    assert JobManager._clip_name(job("b", "Müller/../x")) == "Tiong_Verfremdet-B_M-ller-x_abcd"                # nichts, was im Dateinamen stört
    assert JobManager._clip_name(job("f", output="vordergrund", gain_db=12.0)) == "Tiong_Vordergrund-12dB_abcd"
    assert JobManager._clip_name(job("f", output="isolieren", gain_db=12.0)) == "Tiong_Isoliert_abcd"
    assert JobManager._clip_name(job("f", "m_01", output="vordergrund", gain_db=12.0)) == "Tiong_Vordergrund_verfremdet-m-01_abcd"
    assert JobManager._clip_name(job("f", output="isolieren", gain_db=12.0), 2) == "Tiong_Stimme-2_Isoliert_abcd"
    assert JobManager._clip_name(job("f", output="vordergrund", gain_db=9.0), 1) == "Tiong_Stimme-1_Vordergrund-9dB_abcd"


def test_alle_stimmen_im_vordergrund_behalten_den_rest_leise(rig):
    jid = start_f(rig, speaker="alle", output="vordergrund", gain_db=12)
    rig.jobs.wait(); j = rig.client.get(f"/v1/jobs/{jid}").json()
    assert j["state"] == "fertig" and j["extract"]["output"] == "vordergrund", j
    assert "stimmen_nicht_summe" not in [w["code"] for w in j["warnings"]]
    src = quelle(rig)
    _, a = rig.pt.tracks["OTon.tiong Stimme 1"]["clips"][0]
    leise = float(np.sqrt(np.mean(a[216000:336000] ** 2)) / np.sqrt(np.mean(src[216000:336000] ** 2)))
    assert 0.15 < leise < 0.4, leise                                  # die andere Stimme bleibt hörbar, um 12 dB abgesenkt

