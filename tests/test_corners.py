"""Corner sizes come from the shared scale (--r-xs ... --r-pill), so pages don't drift apart again."""
import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
# Allowed besides the scale: square, circles, and hairline shapes too small for it.
OK = re.compile(r"^(0|1px|2px|50%|var\(--r(-xs|-sm|-lg|-pill)?\)|calc\(var\(--r-lg\) - 1px\))$")


def _parts(value):
    return re.findall(r"calc\([^()]*\([^()]*\)[^()]*\)|\S+", value)


@pytest.mark.parametrize("page", sorted(p.name for p in TEMPLATES.glob("*.html")))
def test_corners_use_the_scale(page):
    text = (TEMPLATES / page).read_text(encoding="utf-8")
    bad = [v for v in re.findall(r"border-radius:\s*([^;}\"]+)", text) if not all(OK.match(x) for x in _parts(v))]
    assert not bad, f"{page}: use a --r token instead of {bad}"


@pytest.mark.parametrize("page", ["index.html", "floor.html", "rewind.html", "help_mobile.html"])
def test_every_corner_token_used_is_defined(page):
    text = (TEMPLATES / page).read_text(encoding="utf-8")
    if "_theme_picker.html" in text:
        text += (TEMPLATES / "_theme_picker.html").read_text(encoding="utf-8")
    used = set(re.findall(r"var\((--r(?:-xs|-sm|-lg|-pill)?)\)", text))
    assert used and all(re.search(re.escape(t) + r":\s*\d+px", text) for t in used)
