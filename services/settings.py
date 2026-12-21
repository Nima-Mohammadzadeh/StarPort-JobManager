"""
Settings kept in the app_settings table (Settings page), with their defaults.

get_settings() never fails on a bad stored value: a number that can't be read falls back to its
default, so one bad entry can't stop every page that reads the settings. save_settings() cleans
values before they are stored.
"""
import re

import db as DB
import ribbon as RIBBON


DEFAULT_TEMPLATE_DIR = r"Z:\3 Encoding and Printing Files\Master Templates"
DEFAULT_PICTURES_DIR = r"Z:\3 Encoding and Printing Files\Template Pictures"


DEFAULT_PRINTERS = "Printer 1\nPrinter 2\nPrinter 3\nPrinter 4"

# Whole-number settings: (default, lowest, highest).
NUMBERS = {"backup_interval_hours": (6, 0, 720), "backup_keep": (60, 1, 10000), "auto_archive_hours": (32, 0, 8760)}
# Settings that can have decimals: (default, lowest, highest).
DECIMALS = {"ribbon_roll_m": (RIBBON.DEFAULT_ROLL_M, 1, 5000), "ribbon_gap_in": (RIBBON.DEFAULT_GAP_IN, 0, 5),
            "ribbon_waste_pct": (RIBBON.DEFAULT_WASTE_PCT, 0, 100)}
YES_NO = {"backup_auto", "auto_archive_cancelled"}
SAVABLE = {"btw_template_dir", "template_pictures_dir", "default_overage_pct", "backup_dir", "rewind_base_url", "printers", "encoders",
           *YES_NO, *NUMBERS, *DECIMALS}


def _clean_names(raw, width, most) -> str:
    """One name per line (commas and semicolons also split), trimmed, no repeats."""
    seen, out = set(), []
    for part in re.split(r"[\n,;]+", str(raw or "")):
        name = " ".join(part.split())[:width]
        if name and name.lower() not in seen:
            seen.add(name.lower()); out.append(name)
    return "\n".join(out[:most])


def clean_printers(raw) -> str:
    """One printer name per line (commas also split), trimmed, no repeats, at most 24 names."""
    return _clean_names(raw, 30, 24)


def clean_encoders(raw) -> str:
    """One encoder name per line (commas also split), trimmed, no repeats, at most 40 names of 40 characters."""
    return _clean_names(raw, 40, 40)


def name_list(text) -> list:
    """A stored one-per-line list (printers, encoders) as a list without blanks."""
    return [n for n in str(text or "").split("\n") if n.strip()]


def whole_number(key, value):
    """A NUMBERS setting as a whole number inside its range; its default if it can't be read."""
    default, low, high = NUMBERS[key]
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return default


def decimal_number(key, value):
    """A DECIMALS setting inside its range; its default if it can't be read."""
    default, low, high = DECIMALS[key]
    try:
        n = float(value)
        return max(low, min(high, n)) if n == n else default
    except (TypeError, ValueError):
        return default


def get_setting(key, default=""):
    with DB.connect() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def get_settings() -> dict:
    with DB.connect() as conn:
        s = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings")}
    return {
        "btw_template_dir":      s.get("btw_template_dir") or DEFAULT_TEMPLATE_DIR,
        "template_pictures_dir": s.get("template_pictures_dir", DEFAULT_PICTURES_DIR),   # "" turns it off
        "default_overage_pct":   s.get("default_overage_pct", "0"),
        "backup_dir":            s.get("backup_dir", ""),
        "backup_interval_hours": whole_number("backup_interval_hours", s.get("backup_interval_hours") or 6),
        "backup_auto":           s.get("backup_auto", "1") == "1",
        "backup_keep":           whole_number("backup_keep", s.get("backup_keep") or 60),
        "rewind_base_url":       s.get("rewind_base_url", ""),
        "printers":              s.get("printers", DEFAULT_PRINTERS),
        "encoders":              s.get("encoders", ""),
        "auto_archive_hours":    whole_number("auto_archive_hours", s.get("auto_archive_hours", "32") or 0),
        "auto_archive_cancelled": s.get("auto_archive_cancelled", "1") == "1",
        **{k: decimal_number(k, s.get(k)) for k in DECIMALS},
    }


def save_settings(data: dict):
    """Store the Settings page's values. Keys it doesn't know are ignored."""
    with DB.connect() as conn:
        for k, v in data.items():
            if k not in SAVABLE:
                continue
            if k in YES_NO:
                v = "1" if v in (True, "1", 1, "true") else "0"
            elif k == "printers":
                v = clean_printers(v)
            elif k == "encoders":
                v = clean_encoders(v)
            elif k in NUMBERS:
                v = whole_number(k, v)
            elif k in DECIMALS:
                v = decimal_number(k, v)
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (k, str(v).strip()))
        conn.commit()
