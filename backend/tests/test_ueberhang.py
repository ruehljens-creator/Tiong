"""Überhang (Handles): Tiong bearbeitet vor und hinter der Markierung mit und setzt nur die Markierung sichtbar ein.
Der Überhang liegt bearbeitet in der Datei; in Pro Tools lassen sich die Clipkanten aufziehen. Nicht beim Merken einer Referenz."""
import numpy as np
from test_jobs_api import start, temp_leer, wait_state
from tiong import errors

SR, SEL = 48000, (720000, 1080000)


def bounces(rig):
    return [(int(b["in_location"]["location"]), int(b["out_location"]["location"])) for n, b in rig.pt.bodies if n == "BounceTrack"]


def fertig(rig, jid):
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    return rig.client.get(f"/v1/jobs/{jid}").json()


def test_vorgabe_eine_sekunde_ueberhang_sichtbar_nur_die_markierung(rig):
    assert rig.client.get("/v1/settings/handles").json() == {"seconds": 1.0}
    j = fertig(rig, start(rig))
    assert j["state"] == "fertig", j
    assert bounces(rig)[0] == (SEL[0] - SR, SEL[1] + SR)                       # mit Überhang exportiert
    imported = [b for n, b in rig.pt.bodies if n == "CreateAudioClips"][0]["clip_list"][0]["clip_info"][0]
    assert imported["src_start_point"]["position"] == SR                       # der Clip beginnt hinter dem Überhang …
    assert imported["src_end_point"]["position"] - SR == SEL[1] - SEL[0]       # … und zeigt genau die Markierung
    start_, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start_ == SEL[0] and len(data) == SEL[1] - SEL[0]
    assert j["result"]["frames"] == SEL[1] - SEL[0] and j["result"]["verified"] is True
    assert max(len(f) for f in rig.pt.files.values()) == SEL[1] - SEL[0] + 2 * SR   # die Datei trägt den Überhang
    assert temp_leer(rig)


def test_ueberhang_ist_bearbeitet_nicht_original(rig):
    fertig(rig, start(rig))
    src = rig.pt.render("OTon", SEL[0] - SR, SEL[1] + SR)[:, 0]
    datei = max(rig.pt.files.values(), key=len)
    vorn = slice(int(0.2 * SR), int(0.8 * SR))                                # mitten im vorderen Überhang
    assert not np.allclose(datei[vorn], src[vorn], atol=1e-3)                 # kein Original im Überhang (Quellenschutz)


def test_ueberhang_null_wie_bisher(rig):
    assert rig.client.put("/v1/settings/handles", json={"seconds": 0}).json() == {"seconds": 0.0}
    j = fertig(rig, start(rig))
    assert j["state"] == "fertig" and bounces(rig)[0] == SEL and "CreateAudioClips" not in rig.pt.calls


def test_ueberhang_am_sessionanfang_wird_gekuerzt(rig):
    rig.pt.selection = (SR // 2, SR // 2 + 5 * SR)
    j = fertig(rig, start(rig))
    assert j["state"] == "fertig", j
    assert bounces(rig)[0] == (0, SR // 2 + 6 * SR)                          # vorn nur so viel, wie da ist
    start_, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start_ == SR // 2 and len(data) == 5 * SR


def test_referenz_merken_ohne_ueberhang(rig):
    rig.pt.selection = SEL
    r = rig.client.post("/v1/jobs", json={"mode": "r"})
    assert r.status_code == 202, r.text
    fertig(rig, r.json()["id"])
    assert bounces(rig) == [SEL]


def test_ohne_teilclip_ehrlicher_rueckweg(rig):
    rig.pt.raise_on["CreateAudioClips"] = errors.TiongError("pt_fehler", "abgelehnt", 502)
    j = fertig(rig, start(rig))
    assert j["state"] == "fertig", j
    assert "ohne_ueberhang" in [w["code"] for w in j["warnings"]]
    start_, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start_ == SEL[0] and len(data) == SEL[1] - SEL[0]
    assert temp_leer(rig)


def test_ersetzen_mit_ueberhang_ueberschreibt_nur_die_markierung(rig):
    vorher = rig.pt.render("OTon", SEL[0] - SR, SEL[0])
    j = fertig(rig, start(rig, placement="replace"))
    assert j["state"] == "fertig", j
    assert np.allclose(rig.pt.render("OTon", SEL[0] - SR, SEL[0]), vorher)   # davor bleibt das Original
    assert rig.pt.tracks["OTon"]["clips"][-1][0] == SEL[0]


def test_einstellung_grenzen(rig):
    assert rig.client.put("/v1/settings/handles", json={"seconds": 2.5}).json() == {"seconds": 2.5}
    assert rig.client.put("/v1/settings/handles", json={"seconds": 6}).status_code == 422
    assert rig.client.put("/v1/settings/handles", json={"seconds": -1}).status_code == 422
    assert rig.client.get("/v1/settings/handles").json() == {"seconds": 2.5}
