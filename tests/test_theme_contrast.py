"""Text must stay readable in every theme: at least 4.5 to 1 contrast (WCAG AA) for each text color on the
backgrounds it is used on. Reads the color tokens straight from the templates, so a new theme or a changed
color is checked without a browser."""
import itertools
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
AA = 4.5
THEMES = {"light": "light", "ocean": "light", "forest": "light",
          "dark": "dark", "midnight": "dark", "vice": "dark"}


def css(name):
    return "\n".join(re.findall(r"<style>(.*?)</style>", (TEMPLATES / name).read_text(encoding="utf-8"), re.S))


def tokens(text, theme):
    """The theme's color variables, later blocks winning, as the browser applies them."""
    mode, out = THEMES[theme], {}
    wanted = [":root", f"html[data-theme={mode}]"]
    if theme == mode:
        wanted.append(f"html[data-theme={mode}]:not([data-palette])")
    else:
        wanted.append(f"html[data-palette={theme}]")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for want in wanted:
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            if sel.strip() == want:
                out.update(re.findall(r"--([\w-]+):\s*([^;}]+)", body))
    return {k: v.strip() for k, v in out.items()}


def lum(color):
    h = color.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    assert re.fullmatch(r"[0-9a-fA-F]{6}", h), f"{color} is not a plain hex color"
    v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def failures(t, pairs):
    """Each pair is (text, background): a token name, a hex color, or a tuple of token names tried in order."""
    def pick(x):
        for name in (x if isinstance(x, tuple) else (x,)):
            if name.startswith("#"):
                return name
            if name in t:
                return t[name]
        raise KeyError(x)
    out = []
    for fg, bg in pairs:
        ratio = contrast(pick(fg), pick(bg))
        if ratio < AA:
            out.append(f"{fg} {pick(fg)} on {bg} {pick(bg)}: {ratio:.2f}")
    return out


STATUS = ("blue", "green", "amber", "red", "violet")


@pytest.mark.parametrize("theme", THEMES)
def test_main_page_text_is_readable(theme):
    t = tokens(css("index.html"), theme)
    pairs = [(fg, bg) for fg in ("ink", "ink-2", "muted")
             for bg in ("canvas", "surface", "sunk", "sunk-2", "field", "hover", "accent-soft")]
    pairs += [("accent", bg) for bg in ("surface", "sunk", "field", "hover", "accent-soft")]
    pairs += [("accent-dark", bg) for bg in ("surface", "sunk", "sunk-2", "accent-soft")]
    pairs += [(s, s + "-soft") for s in STATUS]
    pairs += [(s, bg) for s in STATUS for bg in ("surface", "sunk", "field", "accent-soft")]
    pairs += [(s + "-ink", s + "-soft") for s in ("amber", "red", "green")]
    pairs += [("on-fill", s) for s in STATUS + ("accent",)]                      # filled badges and buttons
    if "st-cancel" in t:
        pairs.append(("st-cancel", "st-cancel-soft"))
    if "nav-bg" in t:
        pairs.append(("nav-ink", "nav-bg"))
        pairs += [("#ffffff", ("fill-blue", "blue")), ("#ffffff", ("fill-green", "green"))]   # Start, Complete
        pairs += [(("btn-ink", "#ffffff"), ("btn-a", "accent")), (("btn-ink", "#ffffff"), ("btn-b", "accent-dark"))]
    assert not failures(t, pairs)


@pytest.mark.parametrize("page", ["floor.html", "rewind.html"])
@pytest.mark.parametrize("theme", THEMES)
def test_handheld_text_is_readable(page, theme):
    t = tokens(css(page) + css("_theme_mobile.html"), theme)
    pairs = [(fg, bg) for fg in ("ink", "muted") for bg in ("canvas", "surface", "sunk")]
    pairs += [(s, s + "-soft") for s in ("blue", "run", "green", "amber")]
    pairs += [(s, "surface") for s in ("blue", "run", "green", "amber", "red")]
    pairs += [(("on-fill", "#ffffff"), s) for s in ("blue", "run", "green", ("ok", "green"))]
    if "hdr" in t:
        pairs.append(("hdr-muted", "hdr"))
    assert not failures(t, pairs)


def test_every_theme_is_checked():
    """A theme added to the picker has to be added here, and to the script that sets it before the page paints."""
    picker = (TEMPLATES / "_theme_picker.html").read_text(encoding="utf-8")
    assert dict(re.findall(r"\{id: '(\w+)',\s*name: '[^']*',\s*mode: '(\w+)'", picker)) == THEMES
    first_paint = (TEMPLATES / "_theme_init.html").read_text(encoding="utf-8")
    assert dict(re.findall(r"(\w+):'(light|dark)'", first_paint)) == THEMES


@pytest.mark.parametrize("page", ["index.html", "floor.html", "rewind.html", "help_mobile.html"])
def test_placeholders_use_the_theme(page):
    """The browser's own grey is too dark to read on the dark themes."""
    assert "::placeholder{color:var(--muted);opacity:1}" in css(page)


def oklab(color):
    """Color as (lightness, a, b), where distance matches how different two colors look."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    r, g, b = (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in (r, g, b))
    l = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * l + .793617785 * m - .0040720468 * s,
            1.9779984951 * l - 2.428592205 * m + .4505937099 * s,
            .0259040371 * l + .7827717662 * m - .808675766 * s)


@pytest.mark.parametrize("theme", THEMES)
def test_statuses_look_different(theme):
    """In progress, on hold, pending, complete and late must not be near the same color."""
    t = tokens(css("index.html"), theme)
    close = [f"{a} {t[a]} and {b} {t[b]}" for a, b in itertools.combinations(STATUS, 2)
             if math.dist(oklab(t[a]), oklab(t[b])) < .08]
    assert not close


def test_theme_button_is_only_on_the_handheld_pages(jm):
    """The main page picks a theme in Settings. Floor and rewind have no Settings, so they keep the button."""
    page_client = jm.app.app.test_client()
    main = page_client.get("/").get_data(as_text=True)
    assert 'id="theme-btn"' not in main and 'id="theme-choices"' in main
    for page in ("/floor", "/rewind"):
        assert 'id="theme-btn"' in page_client.get(page).get_data(as_text=True)
