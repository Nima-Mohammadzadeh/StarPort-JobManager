"""The team's own list of Pantone colors for the proof builder. Pantone's color library is licensed, so none of it is in
the app: people add the colors they use, with the screen color from their own Pantone guide or Pantone Connect. The list
is one app setting. A label keeps its own copy of the color, so changing the list never changes a saved proof."""
import json
import re

from jobmanager import ribbon
from jobmanager.proofs.proof_library import ProofError

KEY = "pantone_colors"
MOST = 300
RIBBON_COLORS = ["Black", *(c["color"] for c in ribbon.COLORED)]


def clean_name(value):
    """"pms 186c" -> "PANTONE 186 C", "Warm Red C" -> "PANTONE Warm Red C"."""
    v = re.sub(r"\s+", " ", value if isinstance(value, str) else "").strip()
    v = re.sub(r"^(pantone|pms)\b\s*", "", v, flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&'-]{0,39}", v):
        raise ProofError("Type the Pantone number or name, like 186 C.")
    m = re.fullmatch(r"([\d-]+) ?([A-Za-z]{1,3})", v)
    return "PANTONE " + (f"{m[1]} {m[2].upper()}" if m else v)


def colors(conn):
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
    try:
        saved = json.loads(row["value"]) if row else []
    except ValueError:
        return []
    return [c for c in saved if isinstance(c, dict) and c.get("name") and c.get("hex")] if isinstance(saved, list) else []


def _change(conn, change):
    conn.execute("BEGIN IMMEDIATE")          # two people adding a color at once: both are kept
    new = sorted(change(colors(conn)), key=lambda c: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", c["name"].lower())])
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (KEY, json.dumps(new)))
    return new


def save(conn, name, hex_color, ribbon_color=""):
    """Add a color, or change the one with that name. Returns (the color, the whole list)."""
    color = {"name": clean_name(name), "hex": str(hex_color or "").strip().lower(), "ribbon": ribbon_color or ""}
    if not re.fullmatch(r"#[0-9a-f]{6}", color["hex"]):
        raise ProofError("The screen color must look like #C8102E.")
    if color["ribbon"] and color["ribbon"] not in RIBBON_COLORS:
        raise ProofError("Pick one of the listed ribbons.")

    def put(have):
        rest = [c for c in have if c["name"].lower() != color["name"].lower()]
        if len(rest) >= MOST:
            raise ProofError(f"The list is full ({MOST} colors). Remove one first.")
        return [*rest, color]
    return color, _change(conn, put)


def remove(conn, name):
    return _change(conn, lambda have: [c for c in have if c["name"].lower() != str(name or "").strip().lower()])
