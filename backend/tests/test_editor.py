"""Editor (Expertenmodus): Bearbeitungsmodell für sich und der Ablauf über die API mit dem Test-Rechenwerk.

Das Test-Rechenwerk hält alles über 4 kHz für Geräusch. Der O-Ton der Mock-Session bekommt deshalb hier einen 6-kHz-Ton dazu.
"""
import tempfile
from pathlib import Path
import numpy as np, pytest
from scipy.signal import stft
from conftest import MCP_TOKEN
from test_jobs_api import temp_leer, wait_state
from tiong import editor, wavio
from tiong.extract import _grid

SR, SEL = 48000, (720000, 1080000)
MCP = {"X-Tiong-Token": MCP_TOKEN}


def amp(sig, f, sr=SR):
    sig = np.asarray(sig, np.float64)
    return abs(np.fft.rfft(sig * np.hanning(len(sig)))[int(round(f * len(sig) / sr))]) / len(sig)


# --- Bearbeitungsmodell -------------------------------------------------------------------
@pytest.fixture
def ed():
    n = SR * 10; t = np.arange(n) / SR; rng = np.random.default_rng(1)
    voice = (0.3 * np.sin(2 * np.pi * 220 * t) * (np.sin(2 * np.pi * 0.5 * t) > 0)).astype(np.float32)
    x = voice + (0.03 * rng.standard_normal(n)).astype(np.float32) + (0.05 * np.sin(2 * np.pi * 50 * t)).astype(np.float32)
    nf, hop = _grid(SR)
    X, C = (stft(s, SR, nperseg=nf, noverlap=nf - hop)[2] for s in (x, voice))
    e = editor.Edit(np.stack([x, 0.5 * x], 1), SR, editor.build_masks(X, C, []), {"geraeusch": ("Geräusch", "Noise"), "stimme1": ("Sprache", "Speech")})
    e.voice = voice
    return e


def test_ohne_bearbeitung_bitgleich_und_ebenen_ergeben_das_original(ed):
    assert np.array_equal(ed.render(), ed.src)
    summe = ed.render(solo="geraeusch") + ed.render(solo="stimme1")
    assert np.abs(summe - ed.src).max() < 2e-4


def test_geraeusch_absenken_wirkt_nur_im_bereich(ed):
    ed.apply({"type": "gain", "layer": "geraeusch", "db": -60, "t0": 2, "t1": 4})
    y = ed.render()
    assert np.array_equal(y[:int(1.85 * SR)], ed.src[:int(1.85 * SR)])              # davor bitgleich (Rand rund 0,1 s)
    assert np.array_equal(y[int(4.15 * SR):], ed.src[int(4.15 * SR):])
    s = slice(int(2.2 * SR), int(3.8 * SR))
    assert np.std(y[s, 0] - ed.voice[s]) < 0.05 * np.std(ed.src[s, 0] - ed.voice[s])


def test_rueckgaengig_und_wiederherstellen(ed):
    ed.apply({"type": "gain", "layer": "stimme1", "db": -12, "t0": 0, "t1": 10})
    assert not np.array_equal(ed.render(), ed.src)
    assert ed.undo() and np.array_equal(ed.render(), ed.src) and not ed.undo()
    assert ed.redo_op() and len(ed.ops) == 1 and not ed.redo_op()
    ed.undo(); ed.apply({"type": "brumm", "t0": 0, "t1": 1}); assert not ed.redo_op()      # neue Bearbeitung leert Wiederherstellen


def test_gainline_weich_und_bei_null_db_bitgleich(ed):
    ed.apply({"type": "gainline", "layer": "alle", "points": [[5, 0], [6, -6], [7, 0]]})
    y = ed.render()
    assert np.array_equal(y[:5 * SR], ed.src[:5 * SR]) and np.array_equal(y[7 * SR:], ed.src[7 * SR:])
    assert abs(y[6 * SR, 0] / ed.src[6 * SR, 0] - 10 ** (-6 / 20)) < 1e-3
    ed.apply({"type": "gainline", "layer": "alle", "points": []})                  # leere Linie ersetzt die vorige
    assert np.array_equal(ed.render(), ed.src)


def test_gainline_einer_ebene(ed):
    ed.apply({"type": "gainline", "layer": "geraeusch", "points": [[0, -40], [10, -40]]})
    y, s = ed.render(), slice(int(1.2 * SR), int(1.8 * SR))                           # dort spricht niemand
    assert np.std(y[s, 0]) < 0.2 * np.std(ed.src[s, 0])


def test_brumm_weg_stimme_bleibt(ed):
    ed.apply({"type": "brumm", "t0": 0, "t1": 10, "hz": 50, "harmonics": 4})
    y, s = ed.render(), slice(3 * SR, 7 * SR)
    assert amp(y[s, 0], 50) < 0.01 * amp(ed.src[s, 0], 50)
    assert amp(y[s, 0], 220) > 0.95 * amp(ed.src[s, 0], 220)


def test_rauschprofil(ed):
    ed.apply({"type": "profil", "t0": 0, "t1": 10, "p0": 1.0, "p1": 1.9, "db": -20})
    s = slice(int(1.2 * SR), int(1.8 * SR))
    assert np.std(ed.render()[s, 0]) < 0.2 * np.std(ed.src[s, 0])


@pytest.mark.parametrize("op", [{"type": "gain", "layer": "gibtsnicht", "db": -6}, {"type": "gain", "db": 40},
                                {"type": "gain", "db": -6, "t0": 5, "t1": 4}, {"type": "gain", "db": -6, "t0": 0, "t1": 11},
                                {"type": "brumm", "hz": 55}, {"type": "profil", "p0": 1, "p1": 1.05}, {"type": "unbekannt"},
                                {"type": "gainline", "points": [[12, 0]]}])
def test_ungueltige_bearbeitungen(ed, op):
    with pytest.raises(Exception) as ex:
        ed.apply(op)
    assert getattr(ex.value, "code", "") == "eingabe_ungueltig" and not ed.ops


# --- Ablauf über die API ------------------------------------------------------------------
def mit_geraeusch(rig):
    start, data = rig.pt.tracks["OTon"]["clips"][0]
    t = np.arange(len(data)) / SR
    rig.pt.tracks["OTon"]["clips"][0] = (start, data + (0.05 * np.sin(2 * np.pi * 6000 * t)).astype(np.float32)[:, None])


def start_e(rig):
    r = rig.client.post("/v1/jobs", json={"mode": "e"})
    assert r.status_code == 202, r.text
    jid = r.json()["id"]
    j = wait_state(rig, jid, ("bearbeitung", "fehler"))
    assert j["state"] == "bearbeitung", j
    return jid


def hoeren(rig, jid, part, t0=0.0, t1=1e9):
    r = rig.client.get(f"/v1/jobs/{jid}/editor/audio", params={"part": part, "t0": t0, "t1": t1})
    assert r.status_code == 200, r.text
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        f.write(r.content); f.flush()
        return wavio.read(f.name)[0]


def test_editor_ablauf_geraeusch_weg_und_einsetzen(rig):
    mit_geraeusch(rig)
    jid = start_e(rig)
    info = rig.client.get(f"/v1/jobs/{jid}/editor").json()
    ids = [l["id"] for l in info["layers"]]
    assert ids[0] == "geraeusch" and "stimme1" in ids
    assert info["selection_s"] == [1.0, 8.5] and abs(info["seconds"] - 9.5) < 1e-3     # Markierung im Überhang von je 1 s
    r = rig.client.post(f"/v1/jobs/{jid}/editor/ops", json={"type": "gain", "layer": "geraeusch", "db": -60})
    assert r.status_code == 200 and r.json()["can_undo"] is True, r.text
    orig, erg = hoeren(rig, jid, "original", 2, 6), hoeren(rig, jid, "ergebnis", 2, 6)
    assert amp(orig[:, 0], 6000) > 0.01 and amp(erg[:, 0], 6000) < 0.02 * amp(orig[:, 0], 6000)
    assert amp(erg[:, 0], 220) > 0.9 * amp(orig[:, 0], 220)
    d = hoeren(rig, jid, "differenz", 2, 6)                                         # was entfernt wurde: das Geräusch
    assert amp(d[:, 0], 6000) > 0.9 * amp(orig[:, 0], 6000) and amp(d[:, 0], 220) < 0.05 * amp(orig[:, 0], 220)
    g = hoeren(rig, jid, "ebene:geraeusch", 2, 6)                                   # die Ebene selbst, unbearbeitet
    assert amp(g[:, 0], 6000) > 0.9 * amp(orig[:, 0], 6000) and amp(g[:, 0], 220) < 0.05 * amp(orig[:, 0], 220)
    assert rig.client.post(f"/v1/jobs/{jid}/editor/finish").status_code == 200
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    j = rig.client.get(f"/v1/jobs/{jid}").json()
    assert j["state"] == "fertig" and j["result"]["verified"] is True, j
    start, data = rig.pt.tracks["OTon.tiong"]["clips"][0]
    assert start == SEL[0] and len(data) == SEL[1] - SEL[0]
    assert amp(data[SR:3 * SR, 0], 6000) < 0.02 * amp(rig.pt.render("OTon", SEL[0] + SR, SEL[0] + 3 * SR)[:, 0], 6000)
    imported = [b for n, b in rig.pt.bodies if n == "ImportAudioToClipList"][-1]["file_list"][0]
    assert Path(imported).name.startswith("Tiong_Editor_" + jid[:4])                 # Clipname sagt, was gemacht wurde
    assert temp_leer(rig)


def test_editor_ohne_bearbeitung_setzt_das_original_ein(rig):
    jid = start_e(rig)
    rig.client.post(f"/v1/jobs/{jid}/editor/finish")
    wait_state(rig, jid, ("fertig", "fehler")); rig.jobs.wait()
    data = rig.pt.tracks["OTon.tiong"]["clips"][0][1]
    assert np.abs(data - rig.pt.render("OTon", *SEL)).max() < 1e-6


def test_editor_rueckgaengig_ueber_api(rig):
    jid = start_e(rig)
    assert rig.client.post(f"/v1/jobs/{jid}/editor/undo").json()["error"]["code"] == "nichts_rueckgaengig"
    rig.client.post(f"/v1/jobs/{jid}/editor/ops", json={"type": "gainline", "layer": "alle", "points": [[1, -6], [3, 0]]})
    info = rig.client.post(f"/v1/jobs/{jid}/editor/undo").json()
    assert info["ops"] == [] and info["can_redo"] is True
    assert rig.client.post(f"/v1/jobs/{jid}/editor/redo").json()["ops"][0]["type"] == "gainline"
    assert rig.client.post(f"/v1/jobs/{jid}/editor/ops", json={"type": "gain", "db": -6, "t0": 3, "t1": 2}).status_code == 400
    rig.client.post(f"/v1/jobs/{jid}/cancel"); rig.jobs.wait()


def test_editor_abbrechen_veraendert_nichts(rig):
    jid = start_e(rig)
    rig.client.post(f"/v1/jobs/{jid}/editor/ops", json={"type": "gain", "layer": "alle", "db": -20})
    rig.client.post(f"/v1/jobs/{jid}/cancel")
    j = wait_state(rig, jid, ("abgebrochen", "fehler")); rig.jobs.wait()
    assert j["state"] == "abgebrochen" and rig.pt.order == ["OTon", "Musik"]
    assert rig.client.get(f"/v1/jobs/{jid}/editor").json()["error"]["code"] == "keine_bearbeitung"
    assert temp_leer(rig)


def test_editor_ton_nicht_ueber_mcp(rig):
    rig.client.put("/v1/settings/mcp", json={"enabled": True, "level": "steuerung", "warning_acknowledged": True})
    jid = start_e(rig)
    for method, url in (("get", f"/v1/jobs/{jid}/editor/audio"), ("get", f"/v1/jobs/{jid}/editor"),
                        ("post", f"/v1/jobs/{jid}/editor/ops"), ("post", f"/v1/jobs/{jid}/editor/finish")):
        r = getattr(rig.client, method)(url, headers=MCP, **({"json": {"type": "brumm"}} if method == "post" else {}))
        assert r.status_code == 403, (url, r.status_code)
    rig.client.post(f"/v1/jobs/{jid}/cancel"); rig.jobs.wait()


def test_editor_zu_lang(rig):
    rig.cfg.editor_max_s = 5.0
    r = rig.client.post("/v1/jobs", json={"mode": "e"})
    j = wait_state(rig, r.json()["id"], ("fehler", "fertig"))
    assert j["error"]["code"] == "selektion_zu_lang"


def test_aufwendige_bearbeitungen_begrenzt(ed):
    for _ in range(editor.MAX_HEAVY):
        ed.apply({"type": "brumm", "t0": 0, "t1": 1})
    with pytest.raises(Exception) as ex:
        ed.apply({"type": "profil", "p0": 1, "p1": 2})
    assert ex.value.code == "eingabe_ungueltig"
    ed.apply({"type": "gain", "db": -3})                                              # anderes geht weiter


def test_rendern_ist_abbrechbar(ed):
    ed.apply({"type": "gain", "layer": "geraeusch", "db": -20})
    with pytest.raises(Exception) as ex:
        ed.render(cancelled=lambda: True)
    assert ex.value.code == "abgebrochen"


def test_ebene_abhoeren_nur_ausschnitt_und_gleich_wie_ganz(ed):
    a, b = 3 * SR, 4 * SR
    ganz = ed.render(solo="geraeusch")[a:b]
    assert np.abs(ed.part("ebene:geraeusch", 3, 4) - ganz).max() < 1e-6


def test_abhoeren_mit_riesigen_zeiten(rig):
    jid = start_e(rig)
    r = rig.client.get(f"/v1/jobs/{jid}/editor/audio", params={"part": "original", "t0": 1e308})
    assert r.status_code == 422
    r = rig.client.get(f"/v1/jobs/{jid}/editor/audio", params={"part": "original", "t0": 9e4 - 1e4, "t1": 86400})
    assert r.status_code == 400 and r.json()["error"]["code"] == "eingabe_ungueltig"
    rig.client.post(f"/v1/jobs/{jid}/cancel"); rig.jobs.wait()


# --- Lautheit ausgleichen -------------------------------------------------------------------
@pytest.fixture
def wechsel():
    """12 s: Satz laut (0–3 s), Pause (3–5 s), Satz 12 dB leiser (5–8 s), Pause, Satz laut (9–12 s); leises Rauschen."""
    n = SR * 12; t = np.arange(n) / SR; rng = np.random.default_rng(2)
    env = np.zeros(n)
    for a, b, g in ((0, 3, 1.0), (5, 8, 0.25), (9, 12, 1.0)):
        env[int(a * SR):int(b * SR)] = g
    silbe = 0.6 + 0.4 * (np.sin(2 * np.pi * 4 * t) > 0)
    voice = (0.2 * env * silbe * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 1100 * t))).astype(np.float32)
    x = voice + (0.002 * rng.standard_normal(n)).astype(np.float32)
    nf, hop = _grid(SR)
    X, C = (stft(s, SR, nperseg=nf, noverlap=nf - hop)[2] for s in (x, voice))
    return editor.Edit(x[:, None], SR, editor.build_masks(X, C, []), {"geraeusch": ("Geräusch", "Noise"), "stimme1": ("Sprache", "Speech")})


def lufs(y, a, b):
    k = editor._k_weight(y[int(a * SR):int(b * SR), 0].astype(np.float64), SR)
    return -0.691 + 10 * np.log10(np.mean(k ** 2) + 1e-12)


def test_lautheit_ausgleichen_macht_saetze_gleich_laut(wechsel):
    vor = lufs(wechsel.src, 0.5, 2.5) - lufs(wechsel.src, 5.5, 7.5)
    v = wechsel.loudness_suggestion(target_lufs=None)
    assert 10 < vor < 14 and v["points"] and v["speech_s"] > 6
    assert wechsel.ops == []                                                        # nur ein Vorschlag
    wechsel.apply({"type": "gainline", "layer": "alle", "points": v["points"]})
    y = wechsel.render()
    assert abs(lufs(y, 0.5, 2.5) - lufs(y, 5.5, 7.5)) < 3
    g = editor.line(v["points"], np.array([4.0, 6.5]))
    assert g[0] <= 0.1 and g[1] > 3                                                 # Pause nicht angehoben, leiser Satz schon
    assert np.abs(y).max() <= 10 ** (-1 / 20) + 1e-3
    assert len(v["points"]) < 40


def test_lautheit_vorschlag_misst_ohne_bisherige_linie_und_haelt_den_bereich(wechsel):
    v = wechsel.loudness_suggestion()
    wechsel.apply({"type": "gainline", "layer": "alle", "points": [[0.0, -3.0], [12.0, -3.0]]})
    assert wechsel.loudness_suggestion()["points"] == v["points"]
    w = wechsel.loudness_suggestion(4.5, 8.5, max_db=6, target_lufs=None)
    pts = dict((t, d) for t, d in w["points"])
    assert pts[0.0] == -3.0 and pts[12.0] == -3.0 and pts[4.5] == -3.0              # außerhalb bleibt die alte Linie
    assert max(d for t, d in w["points"] if 4.5 < t < 8.5) <= 6.0


@pytest.mark.parametrize("args", [(0.0, 1.0, 12.0), (0.0, 12.0, 0.5), (3.0, 1.0, 12.0), (0.0, 12.0, 6.0, 0.1), (0.0, 12.0, 6.0, 6.0), (0.0, 12.0, 6.0, 0.7, -50.0)])
def test_lautheit_ungueltig(wechsel, args):
    from tiong import errors
    with pytest.raises(errors.TiongError):
        wechsel.loudness_suggestion(*args)


def test_lautheit_langsam_braucht_weniger_punkte_und_gleicht_trotzdem_aus(wechsel):
    schnell, langsam = wechsel.loudness_suggestion(window_s=0.2), wechsel.loudness_suggestion(window_s=5.0)
    assert langsam["window_s"] == 5.0 and len(langsam["points"]) <= len(schnell["points"])
    wechsel.apply({"type": "gainline", "layer": "alle", "points": langsam["points"]})
    y = wechsel.render()
    assert abs(lufs(y, 0.5, 2.5) - lufs(y, 5.5, 7.5)) < 4


def test_lautheit_auf_ziel_und_natuerlich(wechsel):
    v = wechsel.loudness_suggestion()                                               # Vorgabe −23 LUFS
    assert v["target_lufs"] == -23.0 and abs(v["after_lufs"] + 23) < 1 and abs(v["integrated_after_lufs"] + 23) < 1.5
    wechsel.apply({"type": "gainline", "layer": "alle", "points": v["points"]})
    y = wechsel.render()
    assert abs(lufs(y, 0.5, 2.5) + 23) < 2 and abs(lufs(y, 5.5, 7.5) + 23) < 3
    g = editor.line(v["points"], np.arange(int(0.6 * SR), int(2.4 * SR), SR // 10) / SR)   # mitten im Satz
    assert np.abs(np.diff(g)).max() <= 6.0 * 0.1 / 0.7 + 0.3                     # langsam: kein Pumpen
    leise = wechsel.loudness_suggestion(target_lufs=-30.0)
    assert abs(leise["after_lufs"] + 30) < 1


def test_lautheit_ueber_api_setzt_nichts(rig):
    jid = start_e(rig)
    r = rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={})
    assert r.status_code == 200, r.text
    assert "points" in r.json() and r.json()["target_lufs"] == -23.0 and "integrated_after_lufs" in r.json()
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"target_lufs": None}).json()["target_lufs"] is None
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"target_lufs": -5}).status_code == 422
    assert rig.client.get(f"/v1/jobs/{jid}/editor").json()["can_undo"] is False
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"max_db": 20}).status_code == 422
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"window_s": 9}).status_code == 422
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"window_s": 2.5}).json()["window_s"] == 2.5
    assert rig.client.post(f"/v1/jobs/{jid}/editor/lautheit", json={"t0": 1, "t1": 2}).status_code in (400, 422)
