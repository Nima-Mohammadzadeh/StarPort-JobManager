"""ribbon.py — which ribbon a job needs, so the operator setting it up doesn't have to know.

The ribbon follows from two things on the job:
  * the label material:  Paper -> AWXFH,  BOPP -> AXR1,  HDPE -> AXR1,  Clear Wet -> AWR1
  * the label width:     up to 2.56" -> the 2.56" ribbon,  wider -> the 4.33" ribbon

The width is the first number of the label size ("2 x 1", '3" x 2"'), the same way the sizes
are written across the shop. A job can also call for a colored ribbon instead; colored ribbons
don't follow the material names, so ribbon_color holds that ribbon's own name (one of COLORED)
and it replaces the material's ribbon, with that ribbon's own width. Blank means the standard
ribbon for the material.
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

# Colored ribbons stocked (Brett, 2026-12-16): name, color, width in mm. Order = the pick list.
COLORED = [
    {"name": "RL GENIUS CSO RC3 110mmx300m", "color": "Blue", "mm": 110},
    {"name": "RL GENIUS CSO RC3 80mmx300m", "color": "Silver", "mm": 80},
    {"name": "H-GLD-80-Z", "color": "Gold", "mm": 80},
    {"name": "RL GENIUS CSO DC200RD 80mmx300m", "color": "Red", "mm": 80},
    {"name": "RL GENIUS CSO DC200Swe 80mmx300m", "color": "White", "mm": 80},
]
for _c in COLORED:
    _c["inches"] = round(_c["mm"] / 25.4, 2)          # 110mm -> 4.33, 80mm -> 3.15
    _c["width"] = f'{_c["inches"]:g}"'

ROLL_M, COLORED_ROLL_M = 450, 300        # meters on a new ribbon roll (Brett, 2026-12-18); Inventory can change it per ribbon
LABEL_GAP = 0.125                        # inches between labels on the roll; hang tags run with none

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


def label_feed(label_size, *names):
    """Inches of ribbon one label takes: the second number of the label size plus the gap to the next label, or None
    without one. names: the job's title and item code, which say when it is a hang tag."""
    nums = _NUM.findall(str(label_size or ""))
    if len(nums) < 2 or not float(nums[1]) > 0:
        return None
    hang_tag = any(re.search(r"\bhang[\s_-]*tags?\b", str(n or ""), re.I) for n in names)
    return float(nums[1]) + (0 if hang_tag else LABEL_GAP)


def roll_meters(code):
    """Meters on a new roll of this ribbon."""
    return COLORED_ROLL_M if colored_ribbon(code) else ROLL_M


def ribbon_width(width):
    if width is None:
        return None
    return NARROW if width <= NARROW_MAX else WIDE


def colored_ribbon(name):
    """The stocked colored ribbon with this name (case and spacing ignored), or None."""
    key = re.sub(r"\s+", " ", str(name or "")).strip().lower()
    return next((c for c in COLORED if c["name"].lower() == key), None) if key else None


STANDARD_WORDS = {"", "none", "no", "n/a", "na", "black", "standard", "std", "-"}


def proof_ribbon(print_color):
    """What a proof's Print Color asks for: None for the standard (black) ribbon, the stocked colored ribbon
    when the color or ribbon name matches one, else {"name": None, "color": <as written>} (not one we stock)."""
    v = re.sub(r"\s+", " ", str(print_color or "")).strip()
    if v.lower() in STANDARD_WORDS:
        return None
    if v.upper().startswith("PANTONE "):          # names its ribbon at the end, "PANTONE 186 C (Red ribbon)". "Red" in its own name doesn't count
        m = re.search(r"\((\w+) ribbon\)$", v)
        if m and m[1].lower() in STANDARD_WORDS:
            return None
        return next((c for c in COLORED if m and c["color"].lower() == m[1].lower()), None) or {"name": None, "color": v}
    hit = colored_ribbon(v) or next((c for c in COLORED if c["color"].lower() == v.lower()), None)
    if not hit:
        hit = next((c for c in COLORED if re.search(rf"\b{c['color']}\b", v, re.I)), None)
    return hit or {"name": None, "color": v}


def proof_mismatch(print_color, ribbon_color):
    """A plain sentence when the job's ribbon doesn't match what the proof calls for, else None."""
    want = proof_ribbon(print_color)
    have = colored_ribbon(ribbon_color) if ribbon_color else None
    if want is None:
        return f"The proof prints with the standard ribbon, but this job is set to the colored ribbon {ribbon_color}." if ribbon_color else None
    if want["name"] is None:
        return f"The proof calls for {want['color']}, which isn't one of the stocked colored ribbons. Check the ribbon before printing."
    if not ribbon_color:
        return f"The proof calls for the {want['color']} colored ribbon ({want['name']}), but this job is set to the standard ribbon."
    if not have or have["name"] != want["name"]:
        return f"The proof calls for the {want['color']} colored ribbon ({want['name']}), but this job is set to {ribbon_color}."
    return None


def callout(material, label_size, color=None):
    """What to tell the operator, or None when the job has neither a material nor a colored ribbon.
    A colored ribbon replaces the material's ribbon and brings its own width.
    {code, width, color, material, text, too_narrow}; width is None when it can't be worked out."""
    mat = material_name(material) or None
    color = (str(color or "")).strip() or None
    if not mat and not color:
        return None
    label_w = label_width(label_size)
    too_narrow = False
    if color:
        c = colored_ribbon(color)
        code = c["name"] if c else color
        shade = c["color"] if c else None
        width = c["width"] if c else None
        too_narrow = bool(c and label_w and label_w > c["inches"])
        text = f"{code} ({shade}, colored)" if shade else f"{code} (colored)"
        if too_narrow:
            text += f": label is wider than this {width} ribbon"
    else:
        code, shade = RIBBONS[mat], None
        width = ribbon_width(label_w)
        text = f"{code} {width}" if width else f"{code} (label size needed for the width)"
    return {"code": code, "width": width, "color": shade or color, "colored": bool(color),
            "material": mat, "text": text, "too_narrow": too_narrow}


def catalog():
    """Every ribbon the shop stocks, in the order the inventory lists them: each standard ribbon in both
    widths, then the colored ribbons at their own width. [{code, width, color}]"""
    out, seen = [], set()
    for code in RIBBONS.values():
        if code not in seen:
            seen.add(code)
            out += [{"code": code, "width": w, "color": None} for w in (NARROW, WIDE)]
    out += [{"code": c["name"], "width": c["width"], "color": c["color"]} for c in COLORED]
    return out


def stocked(ribbon):
    """The (code, width) Inventory counts this call-out under, or None when it isn't a ribbon it lists. A ribbon typed
    by hand may name its width too: AXR1 4.33"."""
    if not ribbon:
        return None
    colored = colored_ribbon(ribbon["code"])
    if colored:
        return colored["name"], colored["width"]
    m = re.fullmatch(r'(\S+?)(?:\s+(\d+(?:\.\d+)?)\s*(?:"|in)?)?', str(ribbon["code"] or "").strip())
    if not m:
        return None
    want = (m[1].lower(), f'{float(m[2]):g}"' if m[2] else ribbon["width"])
    return next(((c["code"], c["width"]) for c in catalog() if (c["code"].lower(), c["width"]) == want), None)


def with_ribbon(job):
    """The job dict with its ribbon call-out under "ribbon". A ribbon typed or picked by hand (the saved
    jobs.ribbon text, kept as "ribbon_text") replaces the one worked out from material and color."""
    if job is None:
        return job
    saved = job.get("ribbon_text") if isinstance(job.get("ribbon"), dict) else job.get("ribbon")
    typed = str(saved or "").strip()
    if typed:
        job["ribbon_text"] = typed
    auto = callout(job.get("material"), job.get("label_size"), job.get("ribbon_color"))
    if not typed:
        job["ribbon"] = auto
        return job
    width = auto["width"] if auto else ribbon_width(label_width(job.get("label_size")))
    job["ribbon"] = {"code": typed, "width": width, "color": auto["color"] if auto else None,
                     "colored": bool(auto and auto["colored"]), "material": auto["material"] if auto else None,
                     "text": f"{typed} {width}" if width else typed,
                     "too_narrow": bool(auto and auto["too_narrow"]), "typed": True}
    return job
