"""Deutsche Textnormalisierung vor der Sprachsynthese (Weg B).

TTS-Modelle sprechen Ziffern, Abkürzungen und Akronyme unzuverlässig (Spike: aus
„z. B.“ wurde „Z. W. D.“). Deshalb schreibt Tiong sie vor der Synthese aus. Reines
Python ohne Abhängigkeiten, damit nichts nachgeladen werden kann.

Reihenfolge: Aussprache-Wörterbuch des Tonmeisters -> Abkürzungen -> Datum/Uhrzeit ->
Währung/Prozent -> Zahlen -> Akronyme.
"""
from __future__ import annotations
import re

_EINER = ["null", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
          "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
_ZEHNER = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
_GROSS = [(10**12, "Billion", "Billionen"), (10**9, "Milliarde", "Milliarden"), (10**6, "Million", "Millionen")]


def _unter_1000(n: int) -> str:
    h, r = divmod(n, 100)
    s = (_EINER[h] + "hundert") if h else ""
    if r == 0:
        return s
    if r < 20:
        return s + _EINER[r]
    z, e = divmod(r, 10)
    return s + ((_EINER[e] + "und") if e else "") + _ZEHNER[z]


def zahl(n: int) -> str:
    """Grundzahl als Wort: 1250 -> 'eintausendzweihundertfünfzig'."""
    if n < 0:
        return "minus " + zahl(-n)
    if n == 0:
        return "null"
    if n == 1:
        return "eins"
    teile = []
    for wert, ein, mehr in _GROSS:
        k, n = divmod(n, wert)
        if k:
            teile.append("eine " + ein if k == 1 else zahl_attr(k) + " " + mehr)
    t, r = divmod(n, 1000)
    wort = (_unter_1000(t) + "tausend") if t else ""
    if r:
        wort += _unter_1000(r) + ("s" if r % 100 == 1 else "")
    if wort:
        teile.append(wort)
    return " ".join(teile)


def zahl_attr(n: int) -> str:
    """Zahl vor einem Hauptwort: 1 -> 'ein', 21 -> 'einundzwanzig', 101 -> 'einhunderteins'."""
    w = zahl(n)
    return "ein" if n == 1 else w


def jahr(n: int) -> str:
    """Jahreszahl: 1989 -> 'neunzehnhundertneunundachtzig', 2021 -> 'zweitausendeinundzwanzig'."""
    if 1100 <= n <= 1999:
        h, r = divmod(n, 100)
        return _unter_1000(h) + "hundert" + (_unter_1000(r) if r else "")
    return zahl(n)


def ordnungszahl(n: int, endung: str = "te") -> str:
    """Ordnungszahl: 3 -> 'dritte', 21 -> 'einundzwanzigste'; endung z. B. 'ten' nach 'am'."""
    sonder = {1: "ers", 3: "drit", 7: "sieb", 8: "ach"}
    if n in sonder:
        return sonder[n] + endung
    stamm = zahl_attr(n) if n != 1 else "ein"
    return stamm + ("s" if n >= 20 else "") + endung


def dezimal(s: str) -> str:
    """'4,5' -> 'vier Komma fünf', '1.250' -> 'eintausendzweihundertfünfzig'."""
    ganz, _, nach = s.partition(",")
    ganz = ganz.replace(".", "").replace(" ", "").replace(" ", "").replace(" ", "")
    w = zahl(int(ganz))
    if nach:
        w += " Komma " + " ".join("eins" if c == "1" else _EINER[int(c)] for c in nach)
    return w


# Abkürzungen: Schreibweise mit und ohne Leerzeichen, Groß-/Kleinschreibung wie geschrieben.
ABKUERZUNGEN = {
    r"z\.\s?B\.": "zum Beispiel", r"d\.\s?h\.": "das heißt", r"u\.\s?a\.": "unter anderem", r"o\.\s?ä\.": "oder ähnlich",
    r"u\.\s?ä\.": "und ähnliche", r"z\.\s?T\.": "zum Teil", r"i\.\s?d\.\s?R\.": "in der Regel", r"v\.\s?a\.": "vor allem",
    r"u\.\s?U\.": "unter Umständen", r"s\.\s?o\.": "siehe oben", r"n\.\s?Chr\.": "nach Christus", r"v\.\s?Chr\.": "vor Christus",
    r"ca\.": "circa", r"bzw\.": "beziehungsweise", r"usw\.": "und so weiter", r"etc\.": "et cetera", r"ggf\.": "gegebenenfalls",
    r"evtl\.": "eventuell", r"inkl\.": "inklusive", r"exkl\.": "exklusive", r"zzgl\.": "zuzüglich", r"vgl\.": "vergleiche",
    r"sog\.": "sogenannte", r"bspw\.": "beispielsweise", r"Nr\.": "Nummer", r"Str\.": "Straße", r"Tel\.": "Telefon",
    r"Dr\.": "Doktor", r"Prof\.": "Professor", r"Dipl\.-Ing\.": "Diplomingenieur", r"Hr\.": "Herr", r"Fr\.": "Frau",
    r"St\.": "Sankt", r"Mio\.": "Millionen", r"Mrd\.": "Milliarden", r"Tsd\.": "Tausend", r"Std\.": "Stunden",
    r"Min\.": "Minuten", r"Sek\.": "Sekunden", r"Jh\.": "Jahrhundert", r"Abs\.": "Absatz", r"Art\.": "Artikel",
}
_ABK = [(re.compile(r"(?<![\wäöüÄÖÜß])" + k + r"(?=\s|[,;:!?)]|$)"), v) for k, v in ABKUERZUNGEN.items()]

EINHEITEN = {"km/h": "Kilometer pro Stunde", "km": "Kilometer", "cm": "Zentimeter", "mm": "Millimeter", "m": "Meter",
             "kg": "Kilogramm", "g": "Gramm", "t": "Tonnen", "l": "Liter", "ml": "Milliliter", "ha": "Hektar",
             "qm": "Quadratmeter", "m²": "Quadratmeter", "km²": "Quadratkilometer", "°C": "Grad Celsius", "kW": "Kilowatt",
             "kWh": "Kilowattstunden", "MW": "Megawatt", "GB": "Gigabyte", "MB": "Megabyte"}
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
# Akronyme, die als Wort gesprochen werden – alle anderen Großbuchstabenfolgen werden buchstabiert.
WORT_AKRONYME = {"NATO", "UNO", "UNESCO", "UNICEF", "NASA", "BAFÖG", "TÜV", "DAX", "ARTE", "PISA", "AIDS", "FIFA", "UEFA",
                 "OPEC", "IKEA", "SWIFT", "BAMF", "FRONTEX", "EUROPOL", "INTERPOL"}
BUCHSTABEN = {"A": "A", "B": "Be", "C": "Ce", "D": "De", "E": "E", "F": "Eff", "G": "Ge", "H": "Ha", "I": "I", "J": "Jott",
              "K": "Ka", "L": "Ell", "M": "Emm", "N": "Enn", "O": "O", "P": "Pe", "Q": "Ku", "R": "Err", "S": "Ess", "T": "Te",
              "U": "U", "V": "Vau", "W": "We", "X": "Ix", "Y": "Ypsilon", "Z": "Zett", "Ä": "Ä", "Ö": "Ö", "Ü": "Ü"}
_DATIV = r"(?:[Aa]m|[Vv]om|[Zz]um|[Bb]eim|[Ss]eit dem|[Bb]is zum|[Aa]b dem|[Nn]ach dem|[Vv]or dem|[Aa]n dem|[Ii]n dem|[Ii]m|dem|den)"
_ZAHL = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"


def normalisiere(text: str, aussprache: dict[str, str] | None = None, akronyme_buchstabieren: bool = True) -> str:
    """Schreibt Zahlen, Datumsangaben, Abkürzungen und Akronyme für die Synthese aus.

    aussprache: Wörterbuch des Tonmeisters (Schreibung -> Ersatzschreibung), z. B. {"Schäuble": "Scheuble"}.
    Es wird zuerst und wortgenau angewendet, damit Korrekturen Vorrang vor allen Regeln haben.
    """
    t = text.replace(" ", " ").replace(" ", " ")
    geschuetzt: list[str] = []

    def schuetze(wort: str) -> str:
        geschuetzt.append(wort)
        return chr(0xE000 + len(geschuetzt) - 1)   # Platzhalter aus dem privaten Unicode-Bereich, von keiner Regel berührt

    for wort, ersatz in sorted((aussprache or {}).items(), key=lambda kv: -len(kv[0])):
        t = re.sub(r"(?<![\wäöüÄÖÜß])" + re.escape(wort) + r"(?![\wäöüÄÖÜß])", lambda m, e=ersatz: schuetze(e), t)
    for muster, ersatz in _ABK:
        t = muster.sub(ersatz, t)

    # Datum: "am 3. März 2021", "3.3.2021", "03.03."
    def datum_monat(m):
        endung = "ten" if m.group(1) else "te"
        j = (" " + jahr(int(m.group(4)))) if m.group(4) else ""
        return (m.group(1) or "") + ordnungszahl(int(m.group(2)), endung) + " " + m.group(3) + j
    t = re.sub(rf"\b({_DATIV}\s+)?(\d{{1,2}})\.\s?({'|'.join(MONATE)})(?:\s+(\d{{4}}))?", datum_monat, t)

    def datum_zahl(m):
        tag, mon = int(m.group(2)), int(m.group(3))
        if not (1 <= tag <= 31 and 1 <= mon <= 12):
            return m.group(0)
        endung = "ten" if m.group(1) else "te"
        j = (" " + jahr(int(m.group(4)))) if m.group(4) else ""
        return (m.group(1) or "") + ordnungszahl(tag, endung) + " " + ordnungszahl(mon, endung) + j
    t = re.sub(rf"\b({_DATIV}\s+)?(\d{{1,2}})\.(\d{{1,2}})\.(?:(\d{{4}})\b)?", datum_zahl, t)

    # Uhrzeit: "14:30 Uhr", "8.15 Uhr", "14 Uhr"
    def uhr(m):
        mi = int(m.group(2)) if m.group(2) else 0
        return zahl_attr(int(m.group(1))) + " Uhr" + ((" " + zahl(mi)) if mi else "")
    t = re.sub(r"\b(\d{1,2})(?:[:.](\d{2}))?\s?Uhr\b", uhr, t)
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", uhr, t)

    # Jahreszahlen nach typischen Wörtern
    t = re.sub(r"\b((?:[Ii]m Jahr|[Ii]m Jahre|[Ss]eit|[Aa]nfang|[Ee]nde|[Mm]itte|[Bb]is|[Vv]on|[Aa]b|[Ii]n)\s+)(1[1-9]\d{2}|20\d{2})\b(?!\s?(?:Euro|€|Prozent|%|Mio|Mill|Mrd|Stück|Akten|Mann|Leute|Menschen))",
               lambda m: m.group(1) + jahr(int(m.group(2))), t)

    # Währung, Prozent, Einheiten
    t = re.sub(rf"({_ZAHL})\s?(?:€|EUR\b)", lambda m: _mit_wort(m.group(1), "Euro"), t)
    t = re.sub(rf"€\s?({_ZAHL})", lambda m: _mit_wort(m.group(1), "Euro"), t)
    t = re.sub(rf"({_ZAHL})\s?\$", lambda m: _mit_wort(m.group(1), "Dollar"), t)
    t = re.sub(rf"({_ZAHL})\s?%", lambda m: _mit_wort(m.group(1), "Prozent"), t)
    einheiten = "|".join(re.escape(e) for e in sorted(EINHEITEN, key=len, reverse=True))
    t = re.sub(rf"({_ZAHL})\s?({einheiten})(?![\wäöüÄÖÜß])", lambda m: _mit_wort(m.group(1), EINHEITEN[m.group(2)]), t)

    # Ordnungszahl vor Hauptwort: "die 3. Sitzung" -> "die dritte Sitzung" (nicht am Satzende)
    t = re.sub(r"\b(\d{1,2})\.(?=\s+[a-zäöü]|\s+[A-ZÄÖÜ][a-zäöüß]+(?:\s|[,.;:!?]))(?<=\d\.)",
               lambda m: ordnungszahl(int(m.group(1))) if _ordnung_plausibel(t, m) else m.group(0), t)

    # übrige Zahlen
    def rest(m):
        s = m.group(0)
        folge = t[m.end():m.end() + 14]
        if "," not in s and "." not in s and re.match(r"\s+(Million|Milliarde|Billion)\b", folge) and int(s) == 1:
            return "eine"
        if "," not in s and "." not in s and re.match(r"\s+[A-ZÄÖÜa-zäöü]", folge) and int(s) == 1:
            return "ein"
        return dezimal(s)
    t = re.sub(_ZAHL, rest, t)

    if akronyme_buchstabieren:
        def akro(m):
            w = m.group(0)
            return w if w in WORT_AKRONYME else " ".join(BUCHSTABEN.get(c, c) for c in w)
        t = re.sub(r"(?<![\wäöüÄÖÜß])[A-ZÄÖÜ]{2,5}(?![\wäöüÄÖÜß])", akro, t)

    t = re.sub(r"[\uE000-\uF8FF]", lambda m: geschuetzt[ord(m.group(0)) - 0xE000], t)
    t = re.sub(r"\s*[–—]\s*", ", ", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def _mit_wort(z: str, wort: str) -> str:
    return ("ein" if z == "1" else dezimal(z)) + " " + wort


def _ordnung_plausibel(t: str, m: re.Match) -> bool:
    """'3.' ist Ordnungszahl, wenn ein Artikel o. Ä. davor steht – sonst eher Satzende."""
    davor = t[max(0, m.start() - 12):m.start()].lower()
    return bool(re.search(r"\b(der|die|das|den|dem|des|im|am|zum|zur|beim|vom|ein|eine|einen|einem|einer|seine?[mnrs]?|ihre?[mnrs]?|unsere?[mnrs]?|jede[mnrs]?)\s$", davor))
