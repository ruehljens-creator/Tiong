import numpy as np, pytest
from tiong import audio, wavio, timing


@pytest.mark.parametrize("sub,tol", [("PCM_16", 1 / 32768), ("PCM_24", 1 / 8388608), ("PCM_32", 1e-7), ("FLOAT", 1e-7)])
@pytest.mark.parametrize("ch", [1, 2])
def test_wav_roundtrip(tmp_path, sub, tol, ch):
    x = np.random.default_rng(1).uniform(-0.9, 0.9, (4801, ch)).astype(np.float32)
    wavio.write(tmp_path / "a.wav", x, 48000, sub)
    y, sr, s = wavio.read(tmp_path / "a.wav")
    assert (sr, s, y.shape) == (48000, sub, x.shape)
    assert np.max(np.abs(x - y)) <= tol


def test_wav_24bit_bitgenau(tmp_path):
    """Lesen und wieder Schreiben verändert kein Bit."""
    x = np.random.default_rng(2).uniform(-1, 1, 5000)
    wavio.write(tmp_path / "a.wav", x, 48000, "PCM_24")
    y, sr, _ = wavio.read(tmp_path / "a.wav")
    wavio.write(tmp_path / "b.wav", y, sr, "PCM_24")
    assert (tmp_path / "a.wav").read_bytes() == (tmp_path / "b.wav").read_bytes()


@pytest.mark.parametrize("sr_in,sr_out", [(48000, 24000), (24000, 48000), (44100, 24000), (24000, 44100), (96000, 16000)])
def test_resample_laenge_und_ton(sr_in, sr_out):
    t = np.arange(sr_in) / sr_in
    y = audio.resample(np.sin(2 * np.pi * 440 * t).astype(np.float32), sr_in, sr_out)
    assert abs(len(y) - sr_out) <= 1
    spec = np.abs(np.fft.rfft(y[: sr_out]))
    assert abs(int(np.argmax(spec)) * sr_out / min(len(y), sr_out) - 440) < 2


def test_fit_length_exakt():
    x = np.ones(1000, np.float32)
    assert len(audio.fit_length(x, 900)) == 900 and len(audio.fit_length(x, 1100)) == 1100
    assert audio.fit_length(x, 1100)[1000:].sum() == 0


def test_kanaele():
    m = np.arange(10, dtype=np.float32)
    assert audio.to_channels(m, 1).shape == (10, 1)
    s = audio.to_channels(m, 2)
    assert s.shape == (10, 2) and np.array_equal(s[:, 0], s[:, 1])
    assert np.allclose(audio.to_mono(s), m)


def test_pegelschutz_und_fades():
    x = np.full(48000, 1.5, np.float32)
    y, db = audio.peak_guard(x, -1.0)
    assert np.max(np.abs(y)) <= 10 ** (-1 / 20) + 1e-6 and db < 0
    z, db0 = audio.peak_guard(np.full(100, 0.5, np.float32))
    assert db0 == 0.0 and np.array_equal(z, np.full(100, 0.5, np.float32))
    f = audio.fade_edges(np.ones(48000, np.float32), 48000, 5)
    assert f[0] == 0 and abs(f[-1]) < 1e-3 and f[24000] == 1 and len(f) == 48000


def test_zerlegen_an_pausen():
    sr, grid = 24000, 960
    x = np.ones(sr * 27, np.float32); x[sr * 8: sr * 8 + 4800] = 0; x[sr * 17: sr * 17 + 4800] = 0     # Pausen bei 8 s und 17 s
    parts = audio.split_at_pauses(x, sr, 10.0, grid)
    assert parts[0][0] == 0 and parts[-1][1] == len(x)
    assert all(a[1] == b[0] for a, b in zip(parts, parts[1:]))                # lückenlos
    assert all((b - a) <= 10 * sr for a, b in parts) and all(a % grid == 0 for a, _ in parts)
    assert sr * 8 <= parts[0][1] <= sr * 8 + 4800 and sr * 17 <= parts[1][1] <= sr * 17 + 4800


def test_zerlegen_kurz_bleibt_ganz():
    assert audio.split_at_pauses(np.ones(24000 * 4, np.float32), 24000, 10.0, 960) == [(0, 96000)]


@pytest.mark.parametrize("factor", [0.85, 0.93, 1.1, 1.18])
def test_zeitdehnung_laenge_und_tonhoehe(factor):
    sr = 24000; t = np.arange(sr * 3) / sr
    y = audio.time_stretch(np.sin(2 * np.pi * 200 * t).astype(np.float32), factor, sr)
    assert abs(len(y) - round(len(t) * factor)) <= 1
    spec = np.abs(np.fft.rfft(y[sr // 2: sr // 2 + sr]))
    assert abs(int(np.argmax(spec)) - 200) <= 3                                # Tonhöhe bleibt
    assert 0.5 < np.sqrt(np.mean(y[sr // 2:-sr // 2] ** 2)) / np.sqrt(0.5) < 1.3


def _synth(seconds, sr=24000):
    return (0.2 * np.sin(2 * np.pi * 200 * np.arange(int(seconds * sr)) / sr)).astype(np.float32)


SR = 24000


def _sound(x, a, b, sr=SR):
    """Anteil der Energie im Bereich a..b (Sekunden)."""
    e = x ** 2
    return float(e[int(a * sr):int(b * sr)].sum() / (e.sum() + 1e-12))


def test_cliplaenge_ist_samplegenau_und_jeder_satz_liegt_unter_dem_original():
    frames = int(10.3 * SR) + 7                                     # krumme Länge
    # Ersatzstimme spricht insgesamt 20 % schneller als das Original
    al = timing.align([(0.5, 3.0, _synth(2.0)), (4.0, 7.0, _synth(2.4)), (8.0, 9.5, _synth(1.2))], SR, frames)
    assert len(al.audio) == frames and al.squeeze == 1.0 and abs(al.tempo - 1.25) < 0.01
    assert all(abs(o) < 0.01 for o in al.offsets)                   # alle Sätze beginnen an ihrer Stelle
    assert _sound(al.audio, 0, 0.49) < 1e-6 and _sound(al.audio, 0.5, 3.1) > 0.25


def test_tempo_je_satz_weicht_nur_wenig_vom_gemeinsamen_tempo_ab():
    # Satz 1 viel zu lang, Satz 2 viel zu kurz: früher extrem gestaucht und mit Loch, jetzt nur ±8 % um das gemeinsame Tempo
    al = timing.align([(0.0, 2.0, _synth(4.0)), (3.0, 7.0, _synth(1.5))], SR, 8 * SR)
    assert len(al.audio) == 8 * SR
    for f in al.factors:
        assert abs(f / al.tempo - 1) <= 0.0801


def test_zu_langer_satz_laesst_den_naechsten_nachruecken_ohne_ueberlappung():
    al = timing.align([(0.0, 2.0, _synth(2.6)), (2.1, 6.0, _synth(4.0))], SR, 7 * SR)
    assert len(al.audio) == 7 * SR and al.offsets[0] == 0.0 and al.offsets[1] > 0.2 and al.squeeze == 1.0


def test_leere_abschnitte_bleiben_still():
    al = timing.align([(0.0, 2.0, np.zeros(0, np.float32)), (3.0, 5.0, _synth(2.0))], SR, 6 * SR)
    assert _sound(al.audio, 0, 2.9) < 1e-6 and len(al.audio) == 6 * SR and al.factors[0] == 0.0


def test_sprachgrenzen_werden_im_signal_gefunden():
    from tiong import audio
    x = np.concatenate([np.zeros(SR), _synth(1.0), np.zeros(SR // 2)])
    a, b = audio.active_span(x, SR)
    assert abs(a / SR - 0.96) < 0.03 and abs(b / SR - 2.04) < 0.03


def test_natuerliche_laenge_dehnt_nicht_und_behaelt_die_pausen():
    y = timing.natural([(1.0, 3.0, _synth(2.5)), (4.0, 6.0, _synth(1.0))], SR, 8 * SR)
    # 1 s Pause vorn, 2,5 s Satz, 1 s Pause (4,0 - 3,0), 1 s Satz, 2 s Rest bis zum Ende der Stelle
    assert len(y) == int(7.5 * SR) and _sound(y, 0, 0.99) < 1e-6 and _sound(y, 3.55, 4.45) < 1e-6


def test_ein_entgleister_satz_reisst_die_anderen_nicht_mit():
    # Fall aus dem Debugprotokoll: Satz 1 kam 36 s statt 2,5 s aus der Synthese; früher sprach danach alles viermal so schnell
    pieces = [(0.0, 2.46, _synth(36.0)), (2.78, 4.78, _synth(2.6)), (5.62, 7.32, _synth(2.0)), (7.72, 11.06, _synth(3.2)), (11.3, 13.88, _synth(2.4))]
    al = timing.align(pieces, SR, int(14.1 * SR))
    assert 0.8 < al.tempo < 1.1 and all(0.75 < f < 1.1 for f in al.factors[1:])   # die übrigen Sätze behalten ihr Tempo
