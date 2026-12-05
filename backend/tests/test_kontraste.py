"""Rechnet die Kontraste der Farben aus app/Sources/Tiong/Theme.swift nach (WCAG 2.1 AA).

Text braucht 4,5:1, Symbole und Ränder von Bedienelementen brauchen 3:1 – jeweils gegen Fenster- und Kartenhintergrund,
hell und dunkel. Die Hintergründe sind die Systemfarben von macOS (gemessen: Fenster #ECECEC / #323232, Karte #FFFFFF / #1E1E1E).
"""
import pathlib, re

SRC = (pathlib.Path(__file__).parent.parent.parent / "app/Sources/Tiong/Theme.swift").read_text(encoding="utf-8")
BG = {"hell": [(0.925, 0.925, 0.925), (1.0, 1.0, 1.0)], "dunkel": [(0.196, 0.196, 0.196), (0.118, 0.118, 0.118)]}


def lum(c):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = map(f, c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def dyn(name, scope=SRC):
    m = re.search(name + r"[:=]\s*dyn\(\(([^)]*)\),\s*\(([^)]*)\)\)", scope)
    assert m, name
    return [tuple(float(v) for v in g.split(",")) for g in m.groups()]


def theme(name):
    return re.search(r"static let " + name + r" = Theme\((.*?)borderWidth", SRC, re.S).group(1)


def test_erklaertexte_und_feldraender():
    for (light, dark), need in ((dyn("grey "), 4.5), (dyn("field "), 3.0)):
        for mode, c in (("hell", light), ("dunkel", dark)):
            for bg in BG[mode]:
                assert contrast(c, bg) >= need, (mode, c, bg, round(contrast(c, bg), 2))


def test_zustandsfarben_und_akzent():
    for name in ("standard", "rotGruen"):
        t = theme(name)
        for key in ("ok", "warning", "error"):                 # Symbole: 3:1; der Text daneben steht in der Textfarbe
            light, dark = dyn(key, t)
            for mode, c in (("hell", light), ("dunkel", dark)):
                for bg in BG[mode]:
                    assert contrast(c, bg) >= 3.0, (name, key, mode, round(contrast(c, bg), 2))
        light, dark = dyn("accent", t)
        on = dict(zip(("hell", "dunkel"), dyn("onAccent", t)))
        for mode, c in (("hell", light), ("dunkel", dark)):
            on_accent = on[mode]
            assert contrast(c, on_accent) >= 4.5, (name, "Schrift auf Akzent", round(contrast(c, on_accent), 2))
            assert contrast(c, BG[mode][0]) >= 3.0, (name, "Akzent", mode, round(contrast(c, BG[mode][0]), 2))      # der Knopf hebt sich vom Fenster ab


def test_hoher_kontrast_ist_wirklich_hoch():
    black = (0, 0, 0)
    for c in ((1, 1, 1), (1.0, 0.85, 0.0), (1.0, 0.55, 0.55)):
        assert contrast(c, black) >= 7.0
