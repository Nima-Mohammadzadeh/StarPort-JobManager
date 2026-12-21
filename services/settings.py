"""
Settings kept in the app_settings table (Settings page), with their defaults.
"""
import re

import db as DB


DEFAULT_TEMPLATE_DIR = r"Z:\3 Encoding and Printing Files\Master Templates"


DEFAULT_PRINTERS = "Printer 1\nPrinter 2\nPrinter 3\nPrinter 4"


def clean_printers(raw) -> str:
    """One printer name per line (commas also split), trimmed, no repeats, at most 24 names."""
    seen, out = set(), []
    for part in re.split(r"[\n,;]+", str(raw or "")):
        name = " ".join(part.split())[:30]
        if name and name.lower() not in seen:
            seen.add(name.lower()); out.append(name)
    return "\n".join(out[:24])


def clean_encoders(raw) -> str:
    """One encoder name per line (commas also split), trimmed, no repeats, at most 40 names of 40 characters."""
    seen, out = set(), []
    for part in re.split(r"[\n,;]+", str(raw or "")):
        name = " ".join(part.split())[:40]
        if name and name.lower() not in seen:
            seen.add(name.lower()); out.append(name)
    return "\n".join(out[:40])


def get_setting(key, default=""):
    with DB.connect() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def get_settings() -> dict:
    with DB.connect() as conn:
        s = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings")}
    return {
        "btw_template_dir":      s.get("btw_template_dir") or DEFAULT_TEMPLATE_DIR,
        "default_overage_pct":   s.get("default_overage_pct", "0"),
        "backup_dir":            s.get("backup_dir", ""),
        "backup_interval_hours": int(s.get("backup_interval_hours", "6") or 6),
        "backup_auto":           s.get("backup_auto", "1") == "1",
        "backup_keep":           int(s.get("backup_keep", "60") or 60),
        "rewind_base_url":       s.get("rewind_base_url", ""),
        "printers":              s.get("printers", DEFAULT_PRINTERS),
        "encoders":              s.get("encoders", ""),
        "auto_archive_hours":    max(0, min(8760, int(s.get("auto_archive_hours", "32") or 0))),
        "auto_archive_cancelled": s.get("auto_archive_cancelled", "1") == "1",
    }
