"""Text normalization for English synthesis: numbers, years, dates, times, currency, units and abbreviations written out.

Counterpart of textnorm_de for recordings in English. The pronunciation dictionary of the user comes first and wins over
every rule. Only text goes in, never audio.
"""
from __future__ import annotations
import re

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")]
_ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
UNITS = {"km": "kilometers", "m": "meters", "cm": "centimeters", "mm": "millimeters", "kg": "kilograms", "g": "grams",
         "mi": "miles", "ft": "feet", "lb": "pounds", "lbs": "pounds", "mph": "miles per hour", "km/h": "kilometers per hour",
         "°C": "degrees Celsius", "°F": "degrees Fahrenheit", "kW": "kilowatts", "kWh": "kilowatt hours", "MW": "megawatts",
         "GB": "gigabytes", "MB": "megabytes", "ha": "hectares", "l": "liters", "ml": "milliliters"}
_ABBR = [(re.compile(r"\bMr\."), "Mister"), (re.compile(r"\bMrs\."), "Missus"), (re.compile(r"\bMs\."), "Miz"),
         (re.compile(r"\bDr\."), "Doctor"), (re.compile(r"\bProf\."), "Professor"), (re.compile(r"\bSt\.(?=\s+[A-Z])"), "Saint"),
         (re.compile(r"\bvs\."), "versus"), (re.compile(r"\be\.g\."), "for example"), (re.compile(r"\bi\.e\."), "that is"),
         (re.compile(r"\betc\."), "et cetera"), (re.compile(r"\bapprox\."), "approximately"), (re.compile(r"\bNo\.(?=\s*\d)"), "number")]
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"


def number(n: int) -> str:
    """Cardinal number in words: 1512 -> 'one thousand five hundred twelve'."""
    if n < 0:
        return "minus " + number(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " hundred" + (" " + number(n % 100) if n % 100 else "")
    for size, name in _SCALES:
        if n >= size:
            return number(n // size) + " " + name + (" " + number(n % size) if n % size else "")
    return str(n)


def ordinal(n: int) -> str:
    """Ordinal number in words: 21 -> 'twenty-first'."""
    words = number(n)
    head, sep, last = words.rpartition("-") if "-" in words.split(" ")[-1] else words.rpartition(" ")
    if last in _ORD:
        last = _ORD[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return head + sep + last


def year(n: int) -> str:
    """Years as spoken: 1990 -> 'nineteen ninety', 2005 -> 'two thousand five', 2019 -> 'twenty nineteen'."""
    if 2000 <= n <= 2009 or n % 1000 == 0:
        return number(n)
    hi, lo = divmod(n, 100)
    if lo == 0:
        return number(hi) + " hundred"
    return number(hi) + " " + (("oh " + _ONES[lo]) if lo < 10 else number(lo))


def decimal(s: str) -> str:
    """'1,500' -> 'one thousand five hundred', '3.75' -> 'three point seven five'."""
    s = s.replace(",", "")
    whole, _, frac = s.partition(".")
    out = number(int(whole))
    if frac:
        out += " point " + " ".join(_ONES[int(d)] for d in frac)
    return out


def normalize(text: str, pronunciation: dict[str, str] | None = None) -> str:
    """Writes out numbers, years, dates, times, currency, units and abbreviations for English synthesis."""
    t = text.replace(" ", " ").replace(" ", " ")
    kept: list[str] = []

    def keep(word: str) -> str:
        kept.append(word)
        return chr(0xE000 + len(kept) - 1)            # placeholder from the private Unicode range, untouched by any rule

    for word, repl in sorted((pronunciation or {}).items(), key=lambda kv: -len(kv[0])):
        t = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", lambda m, r=repl: keep(r), t)
    for pattern, repl in _ABBR:
        t = pattern.sub(repl, t)

    months = "|".join(MONTHS)
    # Dates: "March 3, 2021", "March 3rd", "3 March 2021", "3rd of March"
    t = re.sub(rf"\b({months})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}})\b)?",
               lambda m: m.group(1) + " " + ordinal(int(m.group(2))) + ((", " + year(int(m.group(3)))) if m.group(3) else ""), t)
    t = re.sub(rf"\b((?:[Tt]he\s+)?)(\d{{1,2}})(?:st|nd|rd|th)?(\s+of)?\s+({months})\b(?:,?\s+(\d{{4}})\b)?",
               lambda m: (m.group(1) or "the ") + ordinal(int(m.group(2))) + " of " + m.group(4) + ((" " + year(int(m.group(5)))) if m.group(5) else ""), t)
    t = re.sub(rf"\b({months})\s+(\d{{4}})\b", lambda m: m.group(1) + " " + year(int(m.group(2))), t)

    # Times: "2:30 pm", "14:30", "10 am"
    def clock(m):
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
        spoken = number(h) + ((" oh " + _ONES[mi]) if 0 < mi < 10 else (" " + number(mi)) if mi else "")
        if ap:
            return spoken + " " + " ".join(ap)
        if mi:
            return spoken
        return spoken + (" hundred" if h > 12 or h == 0 else " o'clock")          # 24-hour clock: "fourteen hundred"
    t = re.sub(r"\b(\d{1,2})(?::(\d{2}))?\s?([ap]\.?m\.?)(?!\w)", clock, t, flags=re.I)
    t = re.sub(r"\b(\d{1,2}):(\d{2})()\b", clock, t)

    # Decades: "the 1990s", "the '80s"
    t = re.sub(r"\b(1[1-9]|20)(\d)0s\b", lambda m: year(int(m.group(1) + m.group(2) + "0"))[:-1] + "ies" if m.group(2) != "0"
               else year(int(m.group(1) + "00")) + "s", t)

    # Years after typical words, or standing alone between 1100 and 2099 (not followed by a unit or amount word)
    t = re.sub(r"\b((?:in|since|until|till|by|from|to|before|after|of|around|early|late|mid|year|the year)\s+)(1[1-9]\d{2}|20\d{2})\b",
               lambda m: m.group(1) + year(int(m.group(2))), t, flags=re.I)

    # Currency, percent, units
    def money(m, word):
        amount, scale = m.group(1), m.group(2)
        return decimal(amount) + (" " + scale if scale else "") + " " + (word[:-1] if amount == "1" and not scale else word)
    for sym, word in (("$", "dollars"), ("€", "euros"), ("£", "pounds")):
        t = re.sub(rf"{re.escape(sym)}\s?({_NUM})(?:\s?(million|billion|trillion|thousand))?\b", lambda m, w=word: money(m, w), t)
    t = re.sub(rf"({_NUM})\s?(?:%|percent\b)", lambda m: decimal(m.group(1)) + " percent", t)
    units = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
    t = re.sub(rf"({_NUM})\s?({units})(?![\w/])", lambda m: decimal(m.group(1)) + " " + UNITS[m.group(2)], t)

    # Ordinals: "1st", "22nd", "3rd", "4th"
    t = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", lambda m: ordinal(int(m.group(1))), t)
    # Remaining numbers
    t = re.sub(_NUM, lambda m: decimal(m.group(0)), t)

    t = re.sub(r"[-]", lambda m: kept[ord(m.group(0)) - 0xE000], t)
    t = re.sub(r"\s*[–—]\s*", ", ", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()
