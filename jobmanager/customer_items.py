"""customer_items.py: the items each customer orders, imported from a list they (or we) keep in Excel.

An item is one UPC of one customer: description, label size, inlay, our stock item code, template and proof. New job offers
the items of the customer that was typed and fills itself in from the one picked, and warns about a UPC that isn't on the
list. A customer without a list is never warned about.

    customer_items        one row per item
    customer_item_lists   one row per customer with a list: which heading is which column in their file, and the last import.
                          A removed list keeps its row, marked, so a restore can't bring it back

Nobody on the project had seen a real customer list when this was written, so nothing depends on its layout: the columns are
guessed from the headings and a person checks them (table_file.py).

UPCs are compared with proof_library.upc_key and customers with customers_fit, as everywhere else. Both tables are made at
every start, so they take no database version number. Nothing here makes a job or takes a serial.
"""
import json
import re

from jobmanager import stock_parts as STOCK
from jobmanager.output.generators import validate_upc
from jobmanager.proofs import proof_library as PLIB

# Headings to guess from (table_file.heading). A guess only pre-selects a column: a person checks it.
FIELDS = {
    "upc": ("upc", "upc code", "upc no", "upc number", "gtin", "gtin 12", "gtin 14", "barcode", "barcode no", "bar code", "upc gtin", "ean upc"),
    "description": ("description", "item description", "product description", "item name", "product name", "sales description", "desc", "title", "product", "item"),
    "label_size": ("label size", "size", "tag size", "die size", "label dimensions", "dimensions"),
    "inlay": ("inlay", "inlay type", "rfid inlay", "antenna"),
    "part_number": ("item code", "stock", "stock no", "stock number", "stock code", "stock item code", "stk", "material code"),
    "template": ("template", "bartender template", "template name", "template file", "btw", "btw file", "label template"),
    "proof": ("proof", "proof no", "proof number", "proof id", "pf no", "pf number", "pf"),
}
NAMES = {"upc": "UPC", "description": "Description", "label_size": "Label size", "inlay": "Inlay", "part_number": "Item code",
         "template": "Template", "proof": "Proof"}
DETAILS = tuple(f for f in FIELDS if f != "upc")
MAX_LEN = {"description": 200, "label_size": 40, "inlay": 60, "part_number": 40, "template": 200, "proof": 60}
MOST_ITEMS = 10_000                 # of one customer


class ItemError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS customer_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL, upc TEXT NOT NULL, upc_key TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', label_size TEXT NOT NULL DEFAULT '', inlay TEXT NOT NULL DEFAULT '',
        part_number TEXT NOT NULL DEFAULT '', template TEXT NOT NULL DEFAULT '', proof TEXT NOT NULL DEFAULT '',
        updated_by TEXT, updated_at TEXT NOT NULL, UNIQUE (customer, upc_key))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS customer_item_lists (
        customer TEXT PRIMARY KEY, columns TEXT, file_name TEXT, imported_by TEXT, imported_at TEXT, removed_at TEXT)""")


# ── Reading values ───────────────────────────────────────────────────────────
def clean_upc(value):
    """(the UPC as the app writes it, what is wrong with it, was a dropped first 0 put back).
    Excel drops the 0 a UPC starts with, so 11 digits get it back when the check digit then fits."""
    raw = str(value or "").strip()
    d = re.sub(r"[\s\-'.]", "", raw)
    if not d:
        return "", "No UPC", False
    if re.fullmatch(r"\d{1,20}(\.\d{1,20})?e\+?\d{1,3}", raw.lower()):
        return "", f"{raw} is a number Excel shortened, so digits are missing. Format the column as a whole number and save the file again", False
    if not (d.isascii() and d.isdigit()):
        return "", f"{raw[:40]} is not a UPC", False
    if len(d) == 13 and d[0] == "0" or len(d) == 14 and d[:2] == "00":
        d = d[-12:]
    if len(d) == 11:
        ok = validate_upc("0" + d)["valid"]
        return ("0" + d, None, True) if ok else ("", f"{d} has 11 digits. A UPC has 12, so one is missing", False)
    v = validate_upc(d)
    return (d, None, False) if v["valid"] else ("", f"{d}: {v['error']}", False)


def _text(value, field):
    v = re.sub(r"\s+", " ", str(value)).strip()[:MAX_LEN[field]] if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""
    if field == "label_size":
        return STOCK.clean_size(v)
    return STOCK.clean_part(v) if field == "part_number" else v


def read_rows(rows):
    """{"items": {UPC key: item}, "problems": [{"upc", "description", "why"}], "zeros": UPCs that got their first 0 back}.
    A UPC on two lines counts once when they agree. When they don't, neither is used: the list doesn't say which is right."""
    items, problems, zeros, clash, padded = {}, [], 0, {}, []
    short = any(re.fullmatch(r"\d{11}", re.sub(r"[\s\-'.]", "", str(r.get("upc") or ""))) and clean_upc(r.get("upc"))[1] for r in rows)
    for r in rows:
        upc, why, zero = clean_upc(r.get("upc"))
        desc = _text(r.get("description"), "description")
        if zero and short:                                   # the list leaves off the check digit, not the 0: a fit is luck
            why = f"{upc[1:]} has 11 digits, and so do others in this list that can't be right. Check that the list has the whole UPC"
        if why:
            problems.append({"upc": str(r.get("upc") or "").strip()[:40], "description": desc, "why": why})
            continue
        item = {"upc": upc, **{f: _text(r[f], f) for f in DETAILS if f in r}}
        key = PLIB.upc_key(upc)
        have = items.get(key) or clash.get(key)
        if have and {**have, **item} != have:
            items.pop(key, None)
            if key not in clash:
                problems.append({"upc": upc, "description": desc, "why": "Is on more than one line with different details"})
            clash[key] = have
        elif not have:
            items[key] = item
            padded += [key] if zero else []
    return {"items": items, "problems": problems, "zeros": sum(k in items for k in padded)}


# ── Looking up ───────────────────────────────────────────────────────────────
def names(conn, customer):
    """The customers with a list that are this one, whatever the capitals or Inc. at the end; the same spelling first."""
    who = " ".join(str(customer or "").split())
    if not who:
        return []
    found = [r[0] for r in conn.execute("SELECT DISTINCT customer FROM customer_items ORDER BY customer") if PLIB.customers_fit(r[0], who)]
    return sorted(found, key=lambda n: n.lower() != who.lower())


def find(conn, customer, upc):
    """The item with this UPC on the customer's list, or None."""
    key = PLIB.upc_key(upc)
    for n in names(conn, customer) if key else ():
        r = conn.execute("SELECT * FROM customer_items WHERE customer=? AND upc_key=?", (n, key)).fetchone()
        if r:
            return dict(r)
    return None


def stem(name):
    """A template's file name as it is compared: without its folder, .btw and capitals."""
    return re.sub(r"\.btw$", "", re.split(r"[\\/]", str(name or "").strip())[-1].strip(), flags=re.I).lower()


_PF = re.compile(r"\bPF-[0-9A-Za-z]+", re.I)


def _pf(text):
    m = _PF.search(text or "")
    return (m[0] if m else str(text or "").strip()).upper()


def proof_id(conn, customer, upc):
    """The proof the list names for this UPC, when the UPC wouldn't lead to it by itself. None otherwise."""
    item = find(conn, customer, upc)
    if not item or not item["proof"]:
        return None
    r = conn.execute("""SELECT p.id, p.item, p.customer FROM proof_versions v JOIN proofs p ON p.id=v.proof_id
                         WHERE upper(v.pf_number)=?""", (_pf(item["proof"]),)).fetchone()
    if not r or (PLIB.upc_key(r["item"]) == item["upc_key"] and PLIB.same_customer(r, customer)):
        return None
    return r["id"]


def items(conn, customer):
    """{"customer", "items"} for the Tools screen and New job, each item with "missing": what it still lacks to run.
    None when this customer has no list."""
    who = names(conn, customer)
    if not who:
        return None
    rows = {}
    for n in who:                                            # two lists of one customer: the one spelled as typed wins
        for r in conn.execute("SELECT * FROM customer_items WHERE customer=? ORDER BY description COLLATE NOCASE, upc", (n,)):
            rows.setdefault(r["upc_key"], dict(r))
    proofs = PLIB.by_upc(conn)
    owner = {pf.upper(): pid for pf, pid in conn.execute("SELECT pf_number, proof_id FROM proof_versions WHERE pf_number IS NOT NULL")}
    files = [stem(r[0]) for r in conn.execute("SELECT file_path FROM btw_templates WHERE active=1")]
    known, in_names = set(files), {PLIB.upc_key(d) for f in files for d in re.findall(r"\d{11,14}", f)}
    for i in rows.values():
        missing = []
        pid = owner.get(_pf(i["proof"])) if i["proof"] else None
        if i["proof"] and not pid:
            missing.append(f"Proof {i['proof']} not found")
        mine = PLIB.for_job(proofs, i["upc"], i["customer"], pid)
        if not any(p["approved"] for p in mine):
            missing.append("Proof not approved yet" if mine else "No proof")
        if i["template"] and stem(i["template"]) not in known:
            missing.append("Template not found")
        elif not i["template"] and i["upc_key"] not in in_names:
            missing.append("No template")
        i["missing"] = missing
        del i["upc_key"]
    return {"customer": who[0], "items": list(rows.values())}


def lists(conn):
    """Every customer with a list, for Tools."""
    return [dict(r) for r in conn.execute("""SELECT i.customer, COUNT(*) AS items, MAX(i.updated_at) AS updated_at,
                 l.file_name, l.imported_by, l.imported_at
              FROM customer_items i LEFT JOIN customer_item_lists l ON l.customer=i.customer GROUP BY i.customer ORDER BY i.customer COLLATE NOCASE""")]


def saved_columns(conn, customer):
    """{field: heading} from this customer's last import, or None."""
    for n in names(conn, customer):
        r = conn.execute("SELECT columns FROM customer_item_lists WHERE customer=?", (n,)).fetchone()
        try:
            was = json.loads(r[0]) if r and r[0] else None
        except ValueError:
            was = None
        if isinstance(was, dict) and was.get("upc"):
            return {f: str(h) for f, h in was.items()}
    return None


# ── Changing ─────────────────────────────────────────────────────────────────
def _customer(conn, customer):
    who = " ".join(str(customer or "").split()) if isinstance(customer, str) else ""
    if not who:
        raise ItemError("Enter the customer.")
    if len(who) > 120:
        raise ItemError("That customer name is too long.")
    return (names(conn, who) or [who])[0]                    # one list per customer, however the name is typed


def compare(conn, customer, rows):
    """What importing these lines would do. A detail the file leaves blank keeps what the list has.
    {"customer", "add": [item], "change": [{"item", "was"}], "same": n, "absent": [item], "problems", "zeros", "unknown_codes"}."""
    who = _customer(conn, customer)
    have = {r["upc_key"]: dict(r) for r in conn.execute("SELECT * FROM customer_items WHERE customer=? ORDER BY description COLLATE NOCASE, upc", (who,))}
    read, add, change, same = read_rows(rows), [], [], 0
    for key, item in read["items"].items():
        new = {f: item.get(f, "") for f in DETAILS}
        old = have.get(key)
        if not old:
            add.append({"upc": item["upc"], **new})
            continue
        was = {f: old[f] for f in DETAILS if new[f] and new[f] != old[f]}
        if was:
            change.append({"item": {"upc": old["upc"], **{f: new[f] or old[f] for f in DETAILS}}, "was": was})
        else:
            same += 1
    bad = {PLIB.upc_key(p["upc"]) for p in read["problems"]}  # on the file, only not usable: not "absent"
    absent = [{"upc": r["upc"], "description": r["description"]} for k, r in have.items() if k not in read["items"] and k not in bad]
    codes = {i["part_number"] for i in read["items"].values() if i.get("part_number")}
    return {"customer": who, "add": add, "change": change, "same": same, "absent": absent, "problems": read["problems"], "zeros": read["zeros"],
            "unknown_codes": sorted(c for c in codes if not STOCK.get(conn, c))}


def _who(name):
    if not name:
        raise ItemError("Enter your name.")
    return name


def _put(conn, customer, item, who, ts, row_id=None):
    vals = [item["upc"], PLIB.upc_key(item["upc"]), *(item[f] for f in DETAILS), who, ts]
    if row_id:
        conn.execute(f"UPDATE customer_items SET upc=?, upc_key=?, {', '.join(f + '=?' for f in DETAILS)}, updated_by=?, updated_at=? WHERE id=?", (*vals, row_id))
    else:
        conn.execute(f"""INSERT INTO customer_items (customer, upc, upc_key, {', '.join(DETAILS)}, updated_by, updated_at)
                         VALUES ({', '.join('?' * (len(vals) + 1))})""", (customer, *vals))


def import_rows(conn, customer, rows, columns, file_name, who, ts, remove_absent=False):
    """Save what compare() shows. Call with the write lock held; the caller commits."""
    _who(who)
    d = compare(conn, customer, rows)
    if not d["add"] and not d["change"] and not d["same"]:
        raise ItemError("No line in that list can be used. Check the UPC column.")
    c = d["customer"]
    kept = conn.execute("SELECT COUNT(*) FROM customer_items WHERE customer=?", (c,)).fetchone()[0] - (len(d["absent"]) if remove_absent else 0)
    if kept + len(d["add"]) > MOST_ITEMS:
        raise ItemError(f"A list can hold {MOST_ITEMS:,} items.")
    if remove_absent:
        conn.executemany("DELETE FROM customer_items WHERE customer=? AND upc=?", [(c, i["upc"]) for i in d["absent"]])
    for i in d["change"]:
        row = conn.execute("SELECT id FROM customer_items WHERE customer=? AND upc_key=?", (c, PLIB.upc_key(i["item"]["upc"]))).fetchone()
        _put(conn, c, i["item"], who, ts, row[0])
    for i in d["add"]:
        _put(conn, c, i, who, ts)
    heads = {f: str(h)[:200] for f, h in columns.items() if f in FIELDS and isinstance(h, str) and h.strip()} if isinstance(columns, dict) else {}
    conn.execute("""INSERT INTO customer_item_lists (customer, columns, file_name, imported_by, imported_at) VALUES (?,?,?,?,?)
                    ON CONFLICT(customer) DO UPDATE SET columns=excluded.columns, file_name=excluded.file_name,
                      imported_by=excluded.imported_by, imported_at=excluded.imported_at, removed_at=NULL""",
                 (c, json.dumps(heads), str(file_name or "")[:200], who, ts))
    return {"customer": c, "added": len(d["add"]), "changed": len(d["change"]), "removed": len(d["absent"]) if remove_absent else 0,
            "problems": len(d["problems"])}


def save_item(conn, data, who, ts, row_id=None):
    """Add one item to a list that is there, or change one. Here a blank detail is saved as blank."""
    _who(who)
    old = None
    if row_id:
        old = conn.execute("SELECT * FROM customer_items WHERE id=?", (row_id,)).fetchone()
        if not old:
            raise ItemError("That item is no longer on the list.", 404)
        customer = old["customer"]
    else:
        customer = _customer(conn, data.get("customer"))
        if not names(conn, customer):
            raise ItemError(f"{customer} has no item list yet. Import one in Tools, Customer items.", 409)
    upc, why, _ = clean_upc(data.get("upc"))
    if why:
        raise ItemError(why + ".")
    twin = conn.execute("SELECT id FROM customer_items WHERE customer=? AND upc_key=?", (customer, PLIB.upc_key(upc))).fetchone()
    if twin and twin["id"] != row_id:
        raise ItemError(f"{upc} is already on {customer}'s list.", 409)
    item = {"upc": upc, **{f: _text(data.get(f), f) for f in DETAILS}}
    _put(conn, customer, item, who, ts, row_id)
    return {"customer": customer, **item}


def _close_if_empty(conn, customer, ts):
    if not conn.execute("SELECT 1 FROM customer_items WHERE customer=?", (customer,)).fetchone():
        conn.execute("""INSERT INTO customer_item_lists (customer, removed_at) VALUES (?,?)
                        ON CONFLICT(customer) DO UPDATE SET removed_at=excluded.removed_at""", (customer, ts))


def remove_item(conn, row_id, who, ts):
    _who(who)
    r = conn.execute("SELECT * FROM customer_items WHERE id=?", (row_id,)).fetchone()
    if not r:
        raise ItemError("That item is no longer on the list.", 404)
    conn.execute("DELETE FROM customer_items WHERE id=?", (row_id,))
    _close_if_empty(conn, r["customer"], ts)
    return dict(r)


def remove_list(conn, customer, who, ts):
    _who(who)
    n = conn.execute("DELETE FROM customer_items WHERE customer=?", (customer,)).rowcount
    if not n:
        raise ItemError("That list is no longer there.", 404)
    _close_if_empty(conn, customer, ts)
    return {"customer": customer, "items": n}


def restore(cur, new):
    """For restore_backup.py. A customer's list here now stays exactly as it is, removed ones included. A list only the
    backup has is added."""
    tables = ("customer_items", "customer_item_lists")
    if len(cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name IN (?,?)", tables).fetchall()) < 2:
        return
    here = {r[0] for t in tables for r in cur.execute(f"SELECT customer FROM {t}")}
    for t in tables:
        new.executemany(f"DELETE FROM {t} WHERE customer=?", [(c,) for c in here])
        for r in cur.execute(f"SELECT * FROM {t}").fetchall():
            row = {k: r[k] for k in r.keys() if k != "id"}
            new.execute(f"INSERT INTO {t} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
