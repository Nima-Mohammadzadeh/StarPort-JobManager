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


# ── how much ribbon a job uses ───────────────────────────────────────────────
# Ribbon runs the length of the label plus the gap to the next one, for every label printed.
# The standard ribbons' roll length, the gap and a setup/waste allowance are shared settings;
# a colored ribbon's roll length comes from its name ("...80mmx300m" = 300 m) when it has one.
DEFAULT_ROLL_M = 450.0          # Brett confirmed 450 m for AWXFH / AXR1 / AWR1
DEFAULT_REORDER_AT = 12.0       # Brett: fewer than 12 rolls left = reorder
DEFAULT_GAP_IN = 0.125
DEFAULT_WASTE_PCT = 2.0
_ROLL_LEN = re.compile(r"x\s*(\d+(?:\.\d+)?)\s*m\b", re.I)


_HANGTAG = re.compile(r"hang[\s_-]*tags?\b", re.I)


def is_hangtag(*texts):
    """Hang tags run butted together with no gap between them (Brett). Found from the item / part text."""
    return any(_HANGTAG.search(str(t or "")) for t in texts)


def label_length(label_size):
    """Length along the roll in inches: the second number of the label size, or None."""
    nums = _NUM.findall(str(label_size or ""))
    if len(nums) < 2:
        return None
    v = float(nums[1])
    return v if v > 0 else None


def roll_length_m(ribbon, standard_m=DEFAULT_ROLL_M):
    """Metres on one roll of this ribbon (a callout dict)."""
    if ribbon and ribbon.get("colored"):
        m = _ROLL_LEN.search(ribbon.get("code") or "")
        if m:
            return float(m.group(1))
    return float(standard_m)


def estimate(ribbon, label_size, labels, roll_m=DEFAULT_ROLL_M, gap_in=DEFAULT_GAP_IN, waste_pct=DEFAULT_WASTE_PCT):
    """Ribbon a job will use, or None when there is no ribbon, no label count or no label length.
    {labels, metres, roll_m, rolls (exact), pull (whole rolls to take from stock), text}"""
    length = label_length(label_size)
    labels = int(labels or 0)
    if not ribbon or not length or labels <= 0:
        return None
    per_roll = roll_length_m(ribbon, roll_m)
    metres = labels * (length + max(0.0, float(gap_in))) * 0.0254 * (1 + max(0.0, float(waste_pct)) / 100)
    rolls = metres / per_roll if per_roll > 0 else 0
    pull = max(1, -(-int(round(rolls * 1000)) // 1000))          # ceiling, ignoring float dust
    return {"labels": labels, "metres": round(metres, 1), "roll_m": per_roll, "rolls": round(rolls, 2), "pull": pull,
            "gap_in": max(0.0, float(gap_in)),
            "text": f"{rolls:.2f} rolls ({round(metres):,} m of {per_roll:g} m rolls): pull {pull}"
                    + (" (hang tags, no gap)" if float(gap_in) == 0 else "")}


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
