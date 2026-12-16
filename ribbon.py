"""ribbon.py — which ribbon a job needs, so the operator setting it up doesn't have to know.

The ribbon follows from two things on the job:
  * the label material:  Paper -> AWXFH,  BOPP -> AXR1,  HDPE -> AXR1,  Clear Wet -> AWR1
  * the label width:     up to 2.56" -> the 2.56" ribbon,  wider -> the 4.33" ribbon

The width is the first number of the label size ("2 x 1", '3" x 2"'), the same way the sizes
are written across the shop. A job can also call for a colored ribbon instead; colored ribbons
don't follow the material names, so ribbon_color holds that ribbon's own name and it replaces
the material's ribbon. Blank means the standard ribbon for the material.
"""
import re

# Material -> ribbon. Order is the order the New Job form lists them.
RIBBONS = {
    "Paper": "AWXFH",
    "BOPP": "AXR1",
    "HDPE": "AXR1",
    "Clear Wet": "AWR1",
}
MATERIALS = list(RIBBONS)
NARROW_MAX = 2.56         # labels up to this wide take the narrow ribbon
NARROW, WIDE = '2.56"', '4.33"'

_NUM = re.compile(r"\d+(?:\.\d+)?|\.\d+")


def material_name(value):
    """The material as it is listed ("bopp" -> "BOPP"), None for blank, or "" if it is not one we know."""
    v = re.sub(r"\s+", " ", str(value or "")).strip()
    if not v:
        return None
    for m in MATERIALS:
        if m.lower() == v.lower() or m.replace(" ", "").lower() == v.replace(" ", "").lower():
            return m
    return ""


def label_width(label_size):
    """Width in inches: the first number of the label size, or None if there isn't one."""
    m = _NUM.search(str(label_size or ""))
    if not m:
        return None
    w = float(m.group())
    return w if w > 0 else None


def ribbon_width(width):
    if width is None:
        return None
    return NARROW if width <= NARROW_MAX else WIDE


def callout(material, label_size, color=None):
    """What to tell the operator, or None when the job has neither a material nor a colored ribbon.
    Colored ribbons have their own names, so a colored ribbon's name replaces the material's ribbon.
    {code, width, color, material, text}; width is None when the label size has no width in it."""
    mat = material_name(material) or None
    color = (str(color or "")).strip() or None
    if not mat and not color:
        return None
    code = color or RIBBONS[mat]
    width = ribbon_width(label_width(label_size))
    text = f"{code} {width}" if width else f"{code} (label size needed for the width)"
    if color:
        text += " (colored)"
    return {"code": code, "width": width, "color": color, "material": mat, "text": text}


def with_ribbon(job):
    """The job dict with its ribbon callout added under "ribbon"."""
    if job is not None:
        job["ribbon"] = callout(job.get("material"), job.get("label_size"), job.get("ribbon_color"))
    return job
