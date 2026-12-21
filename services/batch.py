"""
Batch add: checking and filling each row the same way New job does, before anything is created.
"""
import re
from datetime import date
from datetime import timedelta

from generators import DATA_SHEETS, sheet_customer, validate_upc
import db as DB
import ribbon as RIBBON
import stock_parts as STOCK
from services.common import parse_int
from services.jobs import same_ticket
from services.settings import get_settings
from services.template_match import match_templates_fresh
from safe import explain


# Every row goes through prepare_batch() first, both for the "check" the window runs as rows are typed or
# pasted and for the real create, so what the window shows is exactly what gets made:
#   - blanks are filled from the last job with the same UPC (customer, item, size, inlay, part #, LPR),
#   - a blank overage takes the default from Settings (the New job window does the same),
#   - a row without a UPC for a customer that has a data sheet (GO2, CDO, ...) gets that sheet,
#   - a start serial means "I'll specify the start", and quantities pasted as 10,000 are read as 10000,
#   - due dates typed as 12/20/2026, 12/20/26, 12/20 or 2026-12-20 are stored as 2026-12-20.
# Errors stop a row. "missing" lists fields that are blank and that a complete job should have; the window
# asks once before it creates rows that still have them.
BATCH_FILL_FROM_LAST = ("customer", "title", "part_number", "label_size", "inlay_type", "material", "lpr")


BATCH_RECOMMENDED = (("job_ticket", "Ticket"), ("material", "Material"), ("lpr", "LPR"), ("due_date", "Due date"))


def _batch_stock(conn, job, filled, warns):
    """Fill blank label size, inlay and material from the stock list. Never overwrites what was given.
    An item code that isn't on the list is kept (as in New job), with a note."""
    part = job.get("part_number")
    if not part or "stock" in filled:
        return
    row = STOCK.get(conn, part)
    if row is None:
        if filled.get("part_number"):
            return                              # an old part # from the last job: no complaint about the row
        filled["stock"] = False
        warns.append(f"Item code {part} isn't on the stock list, so its label size and inlay aren't filled in")
        return
    filled["stock"] = True
    src = f"stock list ({row['part_number']})"
    for k, v in (("label_size", row.get("label_size")), ("inlay_type", row.get("inlay")),
                 ("material", row.get("ribbon_material"))):
        if job.get(k) in (None, "") and v:
            job[k] = v; filled[k] = {"value": v, "from": src}


_BATCH_NUMBERS = ("quantity", "lpr", "qty_db", "overage_pct", "start_serial")


def batch_kind(v):
    """The row's Type column: "" (decide from the UPC and customer), "upc", "special" or a data sheet key.
    Pasted text is matched too: "UPC item", "Special", a sheet key, its customer or its label. None if unknown."""
    n = re.sub(r"\s+", " ", str(v or "")).strip().lower()
    if n in ("", "auto"):
        return ""
    if n in ("upc", "upc item", "standard", "normal", "normal upc item"):
        return "upc"
    if n in ("special", "special (no upc)", "no upc", "none"):
        return "special"
    for k, c in DATA_SHEETS.items():
        if n in (k, c["customer"].lower(), c["label"].lower(), f"{c['customer'].lower()} database"):
            return k
    return None


def _batch_due(v, today=None):
    """A due date as YYYY-MM-DD, from the ways people type or paste one. ValueError if it can't be read."""
    v = (v or "").strip()
    if not v:
        return None
    today = today or date.today()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2}|\d{4}))?", v)
        if not m:
            raise ValueError(f"Due date \"{v}\" isn't a date. Use 12/20/2026.")
        mo, d = int(m[1]), int(m[2])
        if m[3]:
            y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        else:                                   # no year: the next time that date comes round (allowing a month late)
            y = today.year
            try:
                if date(y, mo, d) < today - timedelta(days=31):
                    y += 1
            except ValueError:
                pass
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        raise ValueError(f"Due date \"{v}\" isn't a real date.")


def prepare_batch(rows):
    """One entry per row: {row, job, filled, errors, missing, template, data_sheet}. Takes nothing."""
    default_ov = (get_settings().get("default_overage_pct") or "").strip()
    default_ov = default_ov if default_ov not in ("", "0") else ""
    seen_tickets, out = {}, []
    with DB.connect() as conn:
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                out.append({"row": i, "job": None, "filled": {}, "errors": ["This row isn't a job"], "missing": [], "warns": [],
                            "template": None, "data_sheet": None})
                continue
            job = {k: (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
            for k in _BATCH_NUMBERS:
                if isinstance(job.get(k), str):
                    job[k] = re.sub(r"[,\s%]", "", job[k])
            filled, errors, missing, warns = {}, [], [], []
            blank = lambda k: job.get(k) in (None, "")
            upc = str(job.get("upc") or "")
            kind = batch_kind(job.pop("kind", ""))
            if kind is None:
                errors.append("Type isn't one of the choices")
            elif kind == "upc":
                job["job_type"] = "standard"
                if not upc:
                    errors.append("A UPC item needs a UPC")
            elif kind:
                job["job_type"] = "special"
                if upc:
                    errors.append("This type has no UPC. Clear the UPC, or choose UPC item")
                if kind == "special":
                    job["no_data_sheet"] = True; job["data_sheet"] = ""
                else:
                    job["data_sheet"] = kind
                    want = DATA_SHEETS[kind]["customer"]
                    if blank("customer"):
                        job["customer"] = want; filled["customer"] = {"value": want, "from": f"the {want} database"}
                    elif sheet_customer(job["customer"]) != want:
                        errors.append(f"The {want} database is only for customer {want}")
            upc_ok = False
            if upc:
                v = validate_upc(upc)
                upc_ok = v["valid"]
                if not upc_ok:
                    errors.append(f"UPC: {v['error']}")
            _batch_stock(conn, job, filled, warns)
            if upc_ok and any(blank(k) for k in BATCH_FILL_FROM_LAST):
                prev = conn.execute(f"SELECT job_number, {', '.join(BATCH_FILL_FROM_LAST)} FROM jobs WHERE upc=? "
                                    "AND status!='Cancelled' ORDER BY id DESC LIMIT 1", (upc,)).fetchone()
                if prev:
                    for k in BATCH_FILL_FROM_LAST:
                        if blank(k) and prev[k] not in (None, ""):
                            job[k] = str(prev[k]); filled[k] = {"value": job[k], "from": f"last job for this UPC ({prev['job_number']})"}
                    _batch_stock(conn, job, filled, warns)
            if blank("overage_pct") and default_ov:
                job["overage_pct"] = default_ov; filled["overage_pct"] = {"value": default_ov, "from": "the default in Settings"}
            job["job_type"] = (job.get("job_type") or ("standard" if upc else "special")).lower()
            if not upc and blank("data_sheet") and not job.get("no_data_sheet"):
                cust = sheet_customer(job.get("customer"))
                key = next((k for k, c in DATA_SHEETS.items() if c["customer"] == cust), None) if cust else None
                if key:
                    job["data_sheet"] = key; filled["data_sheet"] = {"value": key, "from": f"customer {cust}"}
            if not blank("start_serial") and blank("serial_mode"):
                job["serial_mode"] = "manual"
            try:
                job["due_date"] = _batch_due(str(job.get("due_date") or ""))
            except ValueError as e:
                errors.append(explain(e))

            if blank("customer"):
                errors.append("Customer is required")
            if blank("title"):
                errors.append("Item is required")
            if not blank("start_serial") and not upc:
                errors.append("A start serial needs a UPC")
            sheet = job.get("data_sheet")
            for k, label in (("quantity", "Quantity"), ("lpr", "Labels per roll"), ("qty_db", "Qty per DB file"), ("start_serial", "Start serial")):
                try:
                    parse_int(job.get(k), label, required=(k == "quantity" and bool(upc or sheet)))
                except ValueError as e:
                    errors.append(explain(e) + (" when there is a UPC" if k == "quantity" and upc and blank(k) else
                                            f" for the {DATA_SHEETS[sheet]['customer']} data sheet" if k == "quantity" and blank(k) and sheet in DATA_SHEETS else ""))
            try:
                if not 0 <= float(job.get("overage_pct") or 0) <= 100:
                    raise ValueError
            except ValueError:
                errors.append("Over % must be a number from 0 to 100")
            t = str(job.get("job_ticket") or "").lower()
            if t:
                same = same_ticket(conn, t)
                if same:
                    errors.append(f"Ticket already has {', '.join(j['job_number'] for j in same)}")
                elif t in seen_tickets:
                    errors.append(f"Same ticket as row {seen_tickets[t] + 1}")
                seen_tickets.setdefault(t, i)
            if blank("material"):
                pass
            elif RIBBON.material_name(job["material"]) == "":
                errors.append(f"Material must be one of {', '.join(RIBBON.MATERIALS)}")
            if blank("label_size") or blank("inlay_type"):
                missing.append("Item code" if blank("part_number") else "Label size / inlay (the stock list has no details yet)"
                               if filled.get("stock") else "Label size / inlay")
            for k, label in BATCH_RECOMMENDED:
                if blank(k) and not (k == "lpr" and blank("quantity")):
                    missing.append(label)

            tpl = None
            if job.get("template_id"):
                tpl = {"id": job["template_id"], "name": None, "how": "picked"}
            elif not job.get("no_template") and not errors:
                m = match_templates_fresh(upc if upc_ok else "", job.get("customer") or "",
                                          job.get("label_size") or "", job.get("part_number") or "")
                if m["auto_id"] and m["confidence"] in ("upc", "history"):
                    name = next(c["file_name"] for c in m["candidates"] if c["id"] == m["auto_id"])
                    tpl = {"id": m["auto_id"], "name": name, "how": m["confidence"]}
                    job["template_id"] = m["auto_id"]
                elif m["ambiguous"]:
                    missing.append("Template (more than one has this UPC)")
                else:
                    missing.append("Template")
            out.append({"row": i, "job": job, "filled": filled, "errors": errors, "missing": missing, "warns": warns,
                        "template": tpl, "data_sheet": DATA_SHEETS[sheet]["label"] if sheet in DATA_SHEETS else None})
    return out
