"""
inventory.py — stock on hand, one section per kind of thing
===========================================================
The Inventory page and its Excel export show every section in SECTIONS. To add one, give it a Section here: its key,
its names and a function listing what it stocks. The routes, the page, the export and restore pick it up.

    inventory_stock    one row per section, item and width: rolls on hand and its reorder point
    inventory_log      every change to a count, with who and why

Kept in the app database. The tables are made on first use (no migration step), like the Help tips.
Counts change when someone enters them, and when a roll is completed (stock_use.py). The stock log is the only history: nothing about a count goes to the
activity log.
"""
import io
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from jobmanager import ribbon as RIBBON

ROLLS_MAX = 100000


class InventoryError(ValueError):
    pass


@dataclass(frozen=True)
class Section:
    key: str                        # in the address and the database: never change it
    title: str                      # the button on the page and the sheet in the export
    item_label: str                 # what one row is
    history_title: str              # the history sheet in the export
    count_label: str                # in the restore preview
    items: Callable                 # conn -> [(item, width, color)]: what is listed before anything is counted
    reorder_at: float | None = None # the reorder point until one is set; None: no status until then
    has_width: bool = False         # rows have a width and may have a color
    roll_label: str = ""            # what a full roll holds, for the column that says how much
    roll_holds: Callable = lambda item: None    # item -> what a full roll holds until one is set; None: not known


def _ribbons(conn):
    return [(c["code"], c["width"], c["color"]) for c in RIBBON.catalog()]


def _key(name):
    """What the database takes for the same name: it ignores the case of A to Z only (COLLATE NOCASE)."""
    return name.encode().lower()


def _inlays(conn):
    """The inlays on the Inlays list and the stock list, each name once; the list's spelling wins."""
    names = {}
    for sql in ("SELECT name FROM inlays ORDER BY name", "SELECT inlay FROM stock_parts WHERE inlay IS NOT NULL ORDER BY id"):
        for (name,) in conn.execute(sql):
            name = " ".join(str(name).split())
            if name:
                names.setdefault(_key(name), name)
    return [(names[k], "", None) for k in sorted(names)]


SECTIONS = {s.key: s for s in (
    Section("ribbon", "Ribbon", "Ribbon", "Ribbon history", "Ribbon count", _ribbons, reorder_at=12, has_width=True,
            roll_label="Meters on a roll", roll_holds=RIBBON.roll_meters),
    Section("inlays", "Inlays", "Inlay", "Inlay history", "Inlay count", _inlays, roll_label="Inlays on a roll"),
)}


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS inventory_stock (
        section TEXT NOT NULL, item TEXT NOT NULL COLLATE NOCASE, width TEXT NOT NULL DEFAULT '',
        on_hand REAL NOT NULL DEFAULT 0, reorder_at REAL, updated_at TEXT, updated_by TEXT, per_roll REAL,
        PRIMARY KEY (section, item, width))""")
    if "per_roll" not in {r[1] for r in conn.execute("PRAGMA table_info(inventory_stock)")}:     # made before it was kept
        conn.execute("ALTER TABLE inventory_stock ADD COLUMN per_roll REAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS inventory_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, section TEXT NOT NULL, item TEXT NOT NULL,
        width TEXT NOT NULL DEFAULT '', change REAL NOT NULL, on_hand REAL NOT NULL, who TEXT, note TEXT)""")
    # What each completed roll took off (stock_use.py), so reopening it puts the same back.
    conn.execute("""CREATE TABLE IF NOT EXISTS inventory_use (
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE, roll_number INTEGER NOT NULL, section TEXT NOT NULL,
        item TEXT NOT NULL, width TEXT NOT NULL DEFAULT '', rolls REAL NOT NULL, ts TEXT NOT NULL,
        PRIMARY KEY (job_id, roll_number, section))""")


def rows(conn, section) -> list:
    """Everything the section lists, then anything else that has rolls or a reorder point: rolls on hand, reorder
    point, state ("low", "ok", or None without a reorder point) and whether it was ever counted."""
    init_schema(conn)
    stock = {(_key(r["item"]), r["width"]): dict(r)
             for r in conn.execute("SELECT * FROM inventory_stock WHERE section=? ORDER BY item", (section.key,))}
    listed = {(_key(item), width): (item, width, color) for item, width, color in section.items(conn)}
    for key, s in stock.items():                     # one taken off the lists goes once nothing is left to say
        if s["on_hand"] or s["reorder_at"] is not None:
            listed.setdefault(key, (s["item"], s["width"], None))
    counted = {(_key(r["item"]), r["width"])
               for r in conn.execute("SELECT item, width FROM inventory_log WHERE section=?", (section.key,))}
    keys = listed if section.has_width else sorted(listed)         # ribbons keep the pick-list order
    out = []
    for key in keys:
        (item, width, color), s = listed[key], stock.get(key, {})
        on_hand = s.get("on_hand") or 0
        reorder = section.reorder_at if s.get("reorder_at") is None else s["reorder_at"]
        per_roll = s.get("per_roll") or section.roll_holds(item)
        out.append({"item": item, "width": width, "color": color, "on_hand": round(on_hand, 2), "reorder_at": reorder, "per_roll": per_roll,
                    "counted": key in counted,
                    "state": None if reorder is None else "low" if on_hand < reorder else "ok"})
    return out


def _log(conn, section, limit=-1):
    return [dict(r) for r in conn.execute("SELECT * FROM inventory_log WHERE section=? ORDER BY id DESC LIMIT ?",
                                          (section.key, limit))]


def overview(conn) -> list:
    """What the page shows: every section with its rows and its latest changes."""
    init_schema(conn)
    return [{"key": s.key, "title": s.title, "item_label": s.item_label, "has_width": s.has_width, "roll_label": s.roll_label,
             "rows": rows(conn, s), "log": _log(conn, s, 30)} for s in SECTIONS.values()]


def _rolls(value, label, low=0, unit="number of rolls"):
    """A number of rolls, or None for blank."""
    if value is None or value == "":
        return None
    try:
        n = None if isinstance(value, bool) else float(value)
    except (TypeError, ValueError, OverflowError):
        n = None
    if n is None or not low <= n <= ROLLS_MAX:
        raise InventoryError(f"{label} must be a {unit}" + (", 0 or more" if low == 0 else ""))
    return round(n, 2)


def change(conn, section, item, width, data, who) -> float:
    """Set the rolls on hand (on_hand: a count), or add to them (add: + received, - used), and/or the reorder
    point (reorder_at) and/or what a full roll holds (per_roll); blank = the section's usual one. Returns the rolls on hand; the caller commits."""
    item = " ".join(item.split())
    try:
        f"{item}{width}".encode()                   # half a surrogate pair from JSON: SQLite can't take it
    except UnicodeEncodeError:
        item = ""
    if not item:
        raise InventoryError(f"Which {section.item_label.lower()}?")
    count, add = _rolls(data.get("on_hand"), "On hand"), _rolls(data.get("add"), "Rolls", low=-ROLLS_MAX)
    reorder = _rolls(data.get("reorder_at"), "Reorder at")
    per_roll = _rolls(data.get("per_roll"), section.roll_label, unit="number")
    if per_roll == 0:
        raise InventoryError(f"{section.roll_label} must be more than 0")
    if count is None and add is None and "reorder_at" not in data and "per_roll" not in data:
        raise InventoryError("Nothing to change")
    init_schema(conn)
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")                 # two PCs adding rolls at once must both count
    where = (section.key, item, width)
    row = conn.execute("SELECT * FROM inventory_stock WHERE section=? AND item=? AND width=?", where).fetchone()
    before = row["on_hand"] if row else 0
    after = round((before if count is None else count) + (add or 0), 4)      # finer than typed: a small roll takes 0.01 of a ribbon
    if -0.005 <= after < 0:                         # all of what the page shows, which is rounded
        after = 0
    if after < 0:
        raise InventoryError(f"That would leave {after:.2f} rolls. On hand is {before:.2f}.")
    if "reorder_at" not in data:
        reorder = row["reorder_at"] if row else None
    if "per_roll" not in data:
        per_roll = row["per_roll"] if row else None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("""INSERT INTO inventory_stock (section, item, width, on_hand, reorder_at, updated_at, updated_by, per_roll)
        VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(section, item, width) DO UPDATE SET on_hand=excluded.on_hand,
        reorder_at=excluded.reorder_at, updated_at=excluded.updated_at, updated_by=excluded.updated_by, per_roll=excluded.per_roll""",
                 (*where, after, reorder, now, who, per_roll))
    if after != before or count is not None:          # a count of 0 is a count too: restore goes by the history
        why = "counted" if add is None else "received" if add > 0 else "used"
        conn.execute("INSERT INTO inventory_log (ts, section, item, width, change, on_hand, who, note) VALUES (?,?,?,?,?,?,?,?)",
                     (now, *where, round(after - before, 4), after, who, why))
    return round(after, 2)


# ── Excel export ─────────────────────────────────────────────────────────────
STATE_WORDS = {"low": "Reorder", "ok": "OK", None: None}


def _sheet(ws, header, rows):
    """A bold, frozen header row, the rows, and columns wide enough for them."""
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for values in rows:
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in values])
        for cell in ws[ws.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"                # typed text that starts with "=" stays text
            elif isinstance(cell.value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
    for column in ws.columns:
        longest = max(16 if isinstance(c.value, datetime) else len(str(c.value if c.value is not None else "")) for c in column)
        ws.column_dimensions[column[0].column_letter].width = min(60, max(10, longest + 3))


def workbook(conn) -> bytes:
    """The inventory as .xlsx: for each section, what is on hand now and every change, newest first."""
    wb = Workbook()
    wb.remove(wb.active)
    init_schema(conn)
    for s in SECTIONS.values():
        wide = lambda r, *extra: [r["item"], *([r["width"], *extra] if s.has_width else [])]
        _sheet(wb.create_sheet(s.title),
               [s.item_label, *(["Width", "Color"] if s.has_width else []), "On hand", "Reorder at", "Status"],
               [[*wide(r, r["color"]), r["on_hand"], r["reorder_at"], STATE_WORDS[r["state"]]] for r in rows(conn, s)])
        _sheet(wb.create_sheet(s.history_title),
               ["Date", s.item_label, *(["Width"] if s.has_width else []), "Change", "On hand", "Who", "Why"],
               [[datetime.strptime(e["ts"], "%Y-%m-%d %H:%M:%S"), *wide(e), round(e["change"], 2), round(e["on_hand"], 2), e["who"], e["note"]]
                for e in _log(conn, s)])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
