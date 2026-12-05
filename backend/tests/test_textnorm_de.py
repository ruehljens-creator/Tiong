import pytest
from tiong.textnorm_de import normalisiere, zahl, jahr, ordnungszahl, dezimal


@pytest.mark.parametrize("n,wort", [
    (0, "null"), (1, "eins"), (11, "elf"), (16, "sechzehn"), (17, "siebzehn"), (21, "einundzwanzig"), (30, "dreißig"),
    (100, "einhundert"), (101, "einhunderteins"), (1000, "eintausend"), (1250, "eintausendzweihundertfünfzig"),
    (2021, "zweitausendeinundzwanzig"), (1_000_000, "eine Million"), (4_500_000, "vier Millionen fünfhunderttausend"),
    (2_000_000_000, "zwei Milliarden"),
])
def test_zahl(n, wort):
    assert zahl(n) == wort


def test_jahr_und_ordnung():
    assert jahr(1989) == "neunzehnhundertneunundachtzig"
    assert jahr(2021) == "zweitausendeinundzwanzig"
    assert ordnungszahl(3) == "dritte" and ordnungszahl(1, "ten") == "ersten"
    assert ordnungszahl(21) == "einundzwanzigste" and ordnungszahl(7) == "siebte"


def test_dezimal():
    assert dezimal("4,5") == "vier Komma fünf"
    assert dezimal("1.250") == "eintausendzweihundertfünfzig"
    assert dezimal("0,25") == "null Komma zwei fünf"


def test_spike_satz():
    """Der Satz, an dem Piper im Spike gescheitert ist."""
    t = normalisiere("Am 3. März 2021 waren es noch 1.250 Akten, z. B. die von Dr. Schäfer aus Offenbach. "
                     "Die GmbH hat ca. 4,5 Mio. Euro an das BKA gemeldet – das stimmt aber nicht.")
    assert t == ("Am dritten März zweitausendeinundzwanzig waren es noch eintausendzweihundertfünfzig Akten, "
                 "zum Beispiel die von Doktor Schäfer aus Offenbach. Die GmbH hat circa vier Komma fünf Millionen Euro "
                 "an das Be Ka A gemeldet, das stimmt aber nicht.")


@pytest.mark.parametrize("roh,erwartet", [
    ("Das war am 24.12.2019.", "Das war am vierundzwanzigsten zwölften zweitausendneunzehn."),
    ("Der 1. Mai ist frei.", "Der erste Mai ist frei."),
    ("Um 14:30 Uhr ging es los.", "Um vierzehn Uhr dreißig ging es los."),
    ("Um 8 Uhr war Schluss.", "Um acht Uhr war Schluss."),
    ("Das kostet 1 €.", "Das kostet ein Euro."),
    ("Etwa 30 % fehlen.", "Etwa dreißig Prozent fehlen."),
    ("Seit 1998 arbeite ich dort.", "Seit neunzehnhundertachtundneunzig arbeite ich dort."),
    ("Er fuhr 120 km/h.", "Er fuhr einhundertzwanzig Kilometer pro Stunde."),
    ("Das war die 3. Sitzung.", "Das war die dritte Sitzung."),
    ("Wir waren 3. Dann kam er.", "Wir waren drei. Dann kam er."),
    ("Die NATO und die SPD tagten.", "Die NATO und die Ess Pe De tagten."),
    ("Das d.h. usw. gilt bzw. nicht.", "Das das heißt und so weiter gilt beziehungsweise nicht."),
    ("Es waren 1 Million Euro.", "Es waren eine Million Euro."),
])
def test_normalisiere(roh, erwartet):
    assert normalisiere(roh) == erwartet


def test_aussprache_woerterbuch_hat_vorrang():
    t = normalisiere("Herr Nguyen vom BKA kam.", aussprache={"Nguyen": "Nujen", "BKA": "Bundeskriminalamt"})
    assert t == "Herr Nujen vom Bundeskriminalamt kam."


def test_kein_text_geht_verloren():
    roh = "Ich hab das damals selbst gesehen, wie die Unterlagen verschwunden sind."
    assert normalisiere(roh) == roh
