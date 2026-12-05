import numpy as np, pytest
from tiong import errors, wavio
from mock_pt import MockProTools


def test_kontext():
    c = MockProTools().context()
    assert (c.sample_rate, c.bit_depth, c.channels, c.frames, c.track_name) == (48000, 24, 1, 360000, "OTon")


@pytest.mark.parametrize("setup,code", [
    (lambda p: setattr(p, "reachable", False), "pt_nicht_erreichbar"),
    (lambda p: setattr(p, "session_open", False), "keine_session"),
    (lambda p: setattr(p, "selection", (5, 5)), "keine_selektion"),
    (lambda p: setattr(p, "selected", []), "keine_spur"),
])
def test_fehlerfaelle_deutsch(setup, code):
    p = MockProTools(); setup(p)
    with pytest.raises(errors.TiongError) as e:
        p.context()
    assert e.value.code == code and e.value.message[0].isupper()


@pytest.mark.parametrize("ch", [1, 2])
def test_export_ist_genau_die_selektion(tmp_path, ch):
    p = MockProTools(channels=ch); c = p.context()
    x, sr, sub = wavio.read(p.bounce_selection(c, tmp_path))
    assert x.shape == (360000, ch) and sr == 48000 and sub == "PCM_24"
    assert np.max(np.abs(x - p.render("OTon", 720000, 1080000))) < 1e-6


def test_neue_spur_direkt_unter_der_quelle(tmp_path):
    p = MockProTools(); c = p.context()
    wavio.write(tmp_path / "e.wav", np.full((360000, 1), 0.25), 48000, "PCM_24")
    r = p.insert(c, tmp_path / "e.wav", "new_track")
    assert p.order == ["OTon", "OTon.tiong", "Musik"] and (r.start, r.created_track) == (720000, True)
    assert np.allclose(p.render("OTon.tiong", 720000, 1080000), 0.25, atol=1e-6)
    assert np.allclose(p.render("OTon.tiong", 719990, 720000), 0)


def test_ersatz_ueberschreibt_genau_den_bereich(tmp_path):
    p = MockProTools(); c = p.context()
    davor, danach = p.render("OTon", 719000, 720000).copy(), p.render("OTon", 1080000, 1081000).copy()
    wavio.write(tmp_path / "e.wav", np.full((360000, 1), 0.25), 48000, "PCM_24")
    p.insert(c, tmp_path / "e.wav", "replace")
    assert np.allclose(p.render("OTon", 720000, 1080000), 0.25, atol=1e-6)
    assert np.array_equal(p.render("OTon", 719000, 720000), davor) and np.array_equal(p.render("OTon", 1080000, 1081000), danach)


def test_fehler_beim_spot_laesst_keine_leere_spur(tmp_path):
    p = MockProTools(); c = p.context(); p.fail_on = "SpotClipsByID"
    wavio.write(tmp_path / "e.wav", np.zeros((360000, 1)), 48000, "PCM_24")
    with pytest.raises(errors.TiongError):
        p.insert(c, tmp_path / "e.wav", "new_track")
    assert p.order == ["OTon", "Musik"]


def test_massgeblich_ist_die_markierte_region_nicht_die_spurauswahl():
    """Alle Spuren ausgewählt, Region nur auf dem O-Ton – Tiong muss die Region nehmen."""
    p = MockProTools(); p.track_selected = list(p.order)            # alle Spuren im Namensfeld ausgewählt
    assert p.context().track_name == "OTon"
    p.track_selected = []                                           # keine Spur ausgewählt, aber eine Region markiert
    assert p.context().track_name == "OTon"


def test_region_ueber_mehrere_spuren_nimmt_die_spur_mit_ton(tmp_path):
    p = MockProTools(); p.selected = ["Musik", "OTon"]               # Region reicht über eine leere Spur und den O-Ton
    c = p.context()
    assert c.public()["candidates"] == ["OTon", "Musik"] or c.public()["candidates"] == ["Musik", "OTon"]
    c2, path = p.resolve_source(c, tmp_path)
    assert c2.track_name == "OTon" and c2.others == [] and path.exists()
    assert [f.name for f in tmp_path.rglob("*.wav")] == [path.name]          # der Export der stummen Spur ist gelöscht


def test_region_ueber_mehrere_spuren_mit_ton_auf_beiden_wird_abgelehnt(tmp_path):
    p = MockProTools(); p.selected = ["OTon", "Musik"]
    p.tracks["Musik"]["clips"] = list(p.tracks["OTon"]["clips"])
    with pytest.raises(errors.TiongError) as e:
        p.resolve_source(p.context(), tmp_path)
    assert e.value.code == "mehrere_spuren" and "2 Audiospuren" in e.value.message
    assert not list(tmp_path.rglob("*.wav"))                                  # nichts bleibt liegen


def test_region_ueber_mehrere_stumme_spuren(tmp_path):
    p = MockProTools(); p.selected = ["OTon", "Musik"]; p.tracks["OTon"]["clips"] = []
    with pytest.raises(errors.TiongError) as e:
        p.resolve_source(p.context(), tmp_path)
    assert e.value.code == "region_still" and not list(tmp_path.rglob("*.wav"))
