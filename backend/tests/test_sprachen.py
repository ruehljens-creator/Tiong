"""Zweisprachigkeit: Sprache der Oberfläche (Meldungen, Stimmen, Dokumente) und Sprache des O-Tons (Erkennung, Synthese, Zahlen)."""
import json
import pytest
from conftest import MCP_TOKEN
from test_jobs_api import start, wait_state
from tiong.textnorm_en import normalize, ordinal, year

MCP = {"X-Tiong-Token": MCP_TOKEN}


def test_sprache_der_oberflaeche_umschalten_und_merken(rig):
    assert rig.client.get("/v1/settings/language").json() == {"ui": "de"}
    assert rig.client.put("/v1/settings/language", json={"ui": "fr"}).status_code == 422
    assert rig.client.put("/v1/settings/language", json={"ui": "en"}).json() == {"ui": "en"}
    assert json.loads(rig.cfg.settings_file.read_text())["ui_language"] == "en"
    s = rig.client.get("/v1/status").json()
    assert s["protools"]["state_text"] == "Pro Tools is connected." and s["mcp"]["state_text"] == "The MCP server is off."
    m = rig.client.get("/v1/modes").json()
    assert m["a"]["name"] == "Voice conversion" and "Choice of words" in m["a"]["schuetzt_nicht"]
    assert rig.client.get("/v1/settings/appearance").json()["choices"][0]["name"] == "Same as system"
    assert rig.client.get("/v1/settings/mcp").json()["warning"]["title"] == "Turn on the MCP server?"
    rig.client.put("/v1/settings/language", json={"ui": "de"})
    assert rig.client.get("/v1/status").json()["protools"]["state_text"] == "Pro Tools ist verbunden."


def test_mcp_darf_sprache_nur_lesen(rig):
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    assert rig.client.get("/v1/settings/language", headers=MCP).status_code == 200
    assert rig.client.put("/v1/settings/language", headers=MCP, json={"ui": "en"}).json()["error"]["code"] == "nicht_ueber_mcp"


def test_fehler_und_validierung_auf_englisch(rig):
    rig.client.put("/v1/settings/language", json={"ui": "en"})
    r = rig.client.post("/v1/jobs", json={"mode": "a", "voice": "gibtsnicht"})
    assert r.status_code == 404 and r.json()["error"] == {"code": "stimme_unbekannt", "severity": "fehler",
                                                           "message": "The voice “gibtsnicht” is not installed.", "session_changed": False}
    r = rig.client.post("/v1/jobs", json={"mode": "x", "voice": "anna"}).json()["error"]
    assert r["code"] == "eingabe_ungueltig" and r["message"].startswith("The request is incomplete")
    assert rig.client.get("/v1/gibtsnicht").json()["error"]["message"] == "This address does not exist in the Tiong API."


def test_stimmen_und_dokumente_auf_englisch(rig):
    (rig.cfg.voices_dir / "anna.json").write_text(json.dumps({"name": "Weiblich 1", "gender": "w", "description": "Synthetische Stimme",
                                                              "name_en": "Female 1", "description_en": "Synthetic voice"}), encoding="utf-8")
    assert rig.client.get("/v1/voices").json()["voices"][0]["name"] == "Weiblich 1"
    rig.client.put("/v1/settings/language", json={"ui": "en"})
    v = rig.client.get("/v1/voices").json()["voices"][0]
    assert (v["name"], v["description"]) == ("Female 1", "Synthetic voice")
    h = rig.client.get("/v1/docs/handbuch").json()
    assert h["title"] == "Manual" and "Method A" in h["markdown"] and "Weg A" not in h["markdown"]
    assert rig.client.get("/v1/docs/lizenzen").json()["title"] == "Licenses"
    assert rig.client.get("/v1/docs/lizenztexte").json()["markdown"]            # Lizenztexte nur im Wortlaut, ohne Übersetzung


def test_auftrag_auf_englisch_mit_englischem_o_ton(rig):
    rig.client.put("/v1/settings/language", json={"ui": "en"})
    rig.asr.sentences = ["I worked there for 12 years.", "Until 2019."]
    jid = rig.client.post("/v1/jobs", json={"mode": "b", "voice": "anna", "placement": "replace", "language": "en"}).json()["id"]
    j = wait_state(rig, jid, ("freigabe",))
    assert j["language"] == "en" and j["state_text"] == "Transcript is waiting for approval" and rig.asr.language == "en"
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    j = wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert j["state"] == "fertig", j
    assert rig.tts.texts == ["I worked there for twelve years.", "Until twenty nineteen."] and rig.tts.language == "en"
    assert j["summary"].startswith("Done. The result is on the track")


def test_deutscher_o_ton_ist_standard(rig):
    jid = start(rig, "b", "replace"); wait_state(rig, jid, ("freigabe",))
    assert rig.asr.language == "de"
    rig.client.post(f"/v1/jobs/{jid}/approve", json={})
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    assert rig.tts.language == "de" and rig.tts.texts[1] == "Am dritten März waren es zwölf Leute."
    assert rig.client.post("/v1/jobs", json={"mode": "b", "voice": "anna", "language": "fr"}).status_code == 422


def test_namen_bleiben_auch_auf_englisch_verborgen(rig):
    rig.client.put("/v1/settings/language", json={"ui": "en"})
    rig.pt.tracks["Interview Hr Mueller"] = rig.pt.tracks.pop("OTon"); rig.pt.order[0] = "Interview Hr Mueller"; rig.pt.selected = ["Interview Hr Mueller"]
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "warning_acknowledged": True})
    jid = rig.client.post("/v1/jobs", headers=MCP, json={"mode": "a", "voice": "anna"}).json()["id"]
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    s = rig.client.get(f"/v1/jobs/{jid}", headers=MCP).json()["summary"]
    assert "Mueller" not in s and "(name hidden)" in s
    assert "Mueller" in rig.client.get(f"/v1/jobs/{jid}").json()["summary"]


@pytest.mark.parametrize("text,want", [
    ("I worked at the plant for 12 years, until 2019.", "I worked at the plant for twelve years, until twenty nineteen."),
    ("On March 3, 2021 at 2:30 pm we met Dr. Smith.", "On March third, twenty twenty-one at two thirty p m we met Doctor Smith."),
    ("It cost $1.5 million, about 12% more.", "It cost one point five million dollars, about twelve percent more."),
    ("The 3rd report from 1998 says 1,500 people.", "The third report from nineteen ninety-eight says one thousand five hundred people."),
    ("In the 1990s and in 2005, the 21st of May.", "In the nineteen nineties and in two thousand five, the twenty-first of May."),
    ("We left at 14:00 and at 9:05 – late.", "We left at fourteen hundred and at nine oh five, late."),
    ("It was 1 of 2 cases.", "It was one of two cases."),
])
def test_englische_zahlenregel(text, want):
    assert normalize(text) == want


def test_englische_zahlenregel_aussprache_hat_vorrang():
    assert normalize("Ask Siobhan about the 2 files.", {"Siobhan": "Shivawn"}) == "Ask Shivawn about the two files."
    assert [ordinal(n) for n in (1, 2, 3, 12, 20, 21, 100)] == ["first", "second", "third", "twelfth", "twentieth", "twenty-first", "one hundredth"]
    assert [year(n) for n in (1905, 1900, 2000, 2008, 2010)] == ["nineteen oh five", "nineteen hundred", "two thousand", "two thousand eight", "twenty ten"]
