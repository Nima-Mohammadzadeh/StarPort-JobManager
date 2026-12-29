"""
proof_followups.py: chasing customers for proofs, and the reports about them
============================================================================
A follow-up belongs to a proof, or to a tracked item: something a customer orders that may not have a proof yet.
Plain functions taking `conn` and `now`; the caller commits. Every change is also written to proof_log, so the
other PCs refresh.
"""
import csv
import io
import os

from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs import proof_renewals as RENEW
from jobmanager.proofs.proof_library import ProofError

STATUSES = ("To do", "Proof requested", "Proof prepared", "Sent to customer", "Awaiting approval", "Approval received",
            "Follow-up needed", "Resolved")
SCOPES = {"actions": "Action needed", "overdue": "Follow-up due", "required": "Renewal required", "missing": "No proof yet",
          "undocumented": "Approval checks", "soon": "Renew soon", "tracked": "Tracked items", "all": "All"}
IMPORT_LIMIT = 10_000
_NO_PROOF = {"new": "New customer, proof needed", "missing": "Proof needed", "size": "Different label size",
             "many": "More than one proof"}
_PRIORITY = {"required": 1, "new": 2, "missing": 2, "size": 2, "many": 2, "undocumented": 3, "check": 3, "soon": 4,
             "waiting": 5, "current": 6}


def _line(value, limit, what):
    s = str(value).strip() if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""
    if len(s) > limit:
        raise ProofError(f"{what} can be up to {limit} characters.")
    if any(ord(c) < 32 for c in s):
        raise ProofError(f"{what} has to be on one line.")
    return s


def _name(text):
    return " ".join(str(text or "").lower().split())


def _item(text):
    return PLIB.upc_key(text) or _name(text)


def _size(text):
    return _name(PLIB.shown_size(text))


def _note(conn, event, now, who, r, **f):
    conn.execute("INSERT INTO proof_followup_log (ts, event, customer, item, label_size, status, owner, next_date, note, actor) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?)", (PLIB._ts(now), event, r["customer"], r["item"], r["label_size"],
                                                  f.get("status"), f.get("owner"), f.get("next_date"), f.get("note"), who))


def _chase(r, pending_state):
    """What a reminder to the customer would ask for: "approval", "renewal", "confirm" (an approval with no date) or
    "artwork". None when the next step is ours, like a draft."""
    if pending_state == "awaiting":
        return "approval"
    return {"required": "renewal", "soon": "renewal", "undocumented": "confirm", "new": "artwork", "missing": "artwork",
            "size": "artwork"}.get(r["renewal"]["status"])


# --- the list -----------------------------------------------------------------------------------------------------

def rows(conn, today):
    """Every proof, and every tracked item that doesn't match one, with its renewal state and follow-up."""
    follow = conn.execute("SELECT * FROM proof_followups").fetchall()
    for_proof = {f["proof_id"]: f for f in follow if f["proof_id"]}
    for_item = {f["tracked_id"]: f for f in follow if f["tracked_id"]}
    renewals = RENEW.by_proof(conn, today)
    day, out, by_item, customers = f"{today:%Y-%m-%d}", {}, {}, set()
    for p in conn.execute(f"SELECT * FROM ({PLIB._BASE})"):
        r = renewals.get(p["id"])
        if not r:
            pending = PLIB.STATE_LABEL.get(p["pending_state"], "Superseded")
            r = {"status": "waiting", "label": "No approved version" if pending == "Superseded" else pending, "due": None, "days": None, "advice": ""}
        out[p["id"]] = {"proof_id": p["id"], "tracked_id": None, "version_id": p["approved_version_id"], "customer": p["customer"],
                        "item": p["item"], "description": p["description"], "label_size": PLIB.shown_size(p["label_size"]),
                        "pf_number": p["current_pf"], "renewal": r, "followup": for_proof.get(p["id"])}
        out[p["id"]]["remind"] = _chase(out[p["id"]], p["pending_state"])
        by_item.setdefault((_name(p["customer"]), _item(p["item"])), []).append(out[p["id"]])
        customers.add(_name(p["customer"]))
    extra = []
    for t in conn.execute("SELECT * FROM proof_tracked ORDER BY id"):
        same = by_item.get((_name(t["customer"]), _item(t["item"])), [])
        fit = [p for p in same if not t["label_size"] or not p["label_size"] or _size(t["label_size"]) == _size(p["label_size"])]
        if len(fit) == 1:
            fit[0]["tracked_id"] = t["id"]
            fit[0]["followup"] = fit[0]["followup"] or for_item.get(t["id"])
            continue
        why = "many" if fit else "size" if same else "missing" if _name(t["customer"]) in customers else "new"
        extra.append({"proof_id": None, "tracked_id": t["id"], "version_id": None, "customer": t["customer"], "item": t["item"],
                      "description": None, "label_size": PLIB.shown_size(t["label_size"]), "pf_number": None,
                      "renewal": {"status": why, "label": _NO_PROOF[why], "due": None, "days": None, "advice": ""},
                      "followup": for_item.get(t["id"])})
        extra[-1]["remind"] = _chase(extra[-1], None)
    result = list(out.values()) + extra
    for r in result:
        f = r["followup"] = dict(r["followup"]) if r["followup"] else None
        r["overdue"] = bool(f and f["next_date"] and f["next_date"] <= day and f["status"] != "Resolved")
    return result


def _in_scope(r, scope):
    s = r["renewal"]["status"]
    return {"all": True, "overdue": r["overdue"], "tracked": bool(r["tracked_id"]), "required": s == "required",
            "missing": s in _NO_PROOF, "undocumented": s in ("undocumented", "check"), "soon": s == "soon",
            "actions": r["overdue"] or s != "current"}.get(scope, True)


def listing(conn, now, q="", scope="actions"):
    """(the rows wanted, most urgent first; how many rows each scope has for this search)."""
    words = _name(q).split()
    found = []
    for r in rows(conn, now.date()):
        f = r["followup"] or {}
        text = _name(" ".join(str(x) for x in (r["customer"], r["item"], r["description"], r["label_size"], r["pf_number"],
                                                r["renewal"]["label"], f.get("status"), f.get("owner"), f.get("note")) if x))
        if all(w in text for w in words):
            found.append(r)
    counts = {s: sum(_in_scope(r, s) for r in found) for s in SCOPES}
    wanted = [r for r in found if _in_scope(r, scope)]
    wanted.sort(key=lambda r: (0 if r["overdue"] else _PRIORITY[r["renewal"]["status"]], r["renewal"]["due"] or "9999",
                               r["customer"].lower(), r["item"]))
    return wanted, counts


def page(conn, now, q="", scope="actions", number=1, per=50):
    wanted, counts = listing(conn, now, q, scope)
    per = min(200, max(10, per))
    pages = max(1, -(-len(wanted) // per))
    number = min(pages, max(1, number))
    return {"rows": wanted[(number - 1) * per:number * per], "counts": counts, "total": len(wanted), "page": number,
            "pages": pages, "per": per, "statuses": STATUSES, "scopes": SCOPES}


def overdue_count(conn, now):
    return conn.execute("SELECT COUNT(*) FROM proof_followups WHERE next_date<=? AND next_date!='' AND status!='Resolved'",
                        (f"{now:%Y-%m-%d}",)).fetchone()[0]


def for_proof(conn, proof_id, now):
    return next((r for r in rows(conn, now.date()) if r["proof_id"] == proof_id), None)


# --- changes ------------------------------------------------------------------------------------------------------

def find(conn, proof_id, tracked_id, now):
    r = next((r for r in rows(conn, now.date()) if (proof_id and r["proof_id"] == proof_id)
              or (not proof_id and tracked_id and r["tracked_id"] == tracked_id)), None)
    if not r:
        raise ProofError("That item is no longer on the list. Reload it.", 404)
    return r


def save(conn, proof_id, tracked_id, d, who, now, event="Follow-up saved"):
    """Set a follow-up. d: status, owner, next_date, note and rev (the revision this PC last saw, 0 for none).
    event: what the follow-up history calls it."""
    status = d.get("status")
    if status not in STATUSES:
        raise ProofError("Choose a follow-up status.")
    owner, note, when = _line(d.get("owner"), 100, "The owner"), _line(d.get("note"), 500, "The note"), _line(d.get("next_date"), 10, "The date")
    if when and (not RENEW.parse(when) or RENEW.parse(when).isoformat() != when):
        raise ProofError("Enter the next follow-up as a date.")
    r = find(conn, proof_id, tracked_id, now)
    old = r["followup"]
    if (old["rev"] if old else 0) != d.get("rev", 0):
        raise ProofError("Someone else changed this follow-up just now. Reload it and try again.", 409)
    if status == "Resolved":
        if r["renewal"]["status"] not in ("current", "soon"):
            raise ProofError("This can't be resolved yet: it needs an approved proof that is in date, with the approval date on record.", 409)
        when = ""                                # nothing left to chase; the renewal date still shows on the proof
    f = {"status": status, "owner": owner or None, "next_date": when or None, "note": note or None}
    # A tracked item that has its proof now is followed up on the proof from here on.
    pid, tid = r["proof_id"], None if r["proof_id"] else r["tracked_id"]
    values = (pid, tid, *f.values(), (old["rev"] if old else 0) + 1, who, PLIB._ts(now))
    if old:
        conn.execute("UPDATE proof_followups SET proof_id=?, tracked_id=?, status=?, owner=?, next_date=?, note=?, rev=?, "
                     "updated_by=?, updated_at=? WHERE id=?", (*values, old["id"]))
    else:
        conn.execute("INSERT INTO proof_followups (proof_id, tracked_id, status, owner, next_date, note, rev, updated_by, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", values)
    _note(conn, event, now, who, r, **f)
    PLIB.log(conn, "followup", now, pid, None, who, ("Follow-up" if event == "Follow-up saved" else event) + ": " + ", ".join(x for x in (status, owner, when and f"next {when}") if x))


def track(conn, items, who, now):
    """Add items to the tracked list. items: dicts with customer, item and label_size. Ones already there are skipped."""
    if not isinstance(items, list) or not items:
        raise ProofError("Enter a customer and an item.")
    if len(items) > IMPORT_LIMIT:
        raise ProofError(f"Up to {IMPORT_LIMIT:,} items can be added at once.")
    have = {(_name(t["customer"]), _item(t["item"]), _size(t["label_size"])) for t in conn.execute("SELECT * FROM proof_tracked")}
    added = 0
    for n, i in enumerate(items, 1):
        i = i if isinstance(i, dict) else {}
        where = f"Row {i.get('row', n)}: " if len(items) > 1 else ""
        try:
            t = {"customer": _line(i.get("customer"), 120, "The customer"), "item": _line(i.get("item"), 80, "The item"),
                 "label_size": _line(i.get("label_size"), 60, "The label size") or None}
        except ProofError as e:
            raise ProofError(where + str(e))
        if not t["customer"] or not t["item"]:
            raise ProofError(where + "Enter a customer and an item.")
        key = (_name(t["customer"]), _item(t["item"]), _size(t["label_size"]))
        if key in have:
            continue
        have.add(key)
        conn.execute("INSERT INTO proof_tracked (customer, item, label_size, added_by, added_at) VALUES (?,?,?,?,?)",
                     (*t.values(), who, PLIB._ts(now)))
        _note(conn, "Item tracked", now, who, t)
        added += 1
    if added:
        PLIB.log(conn, "tracked", now, None, None, who, f"{added} items tracked")
    return {"added": added, "skipped": len(items) - added}


def read_csv(data):
    """The items in a CSV file with Customer, UPC / Item Number and (if known) Label Size columns."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")          # saved by Excel as plain CSV
    try:
        table = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        raise ProofError("That file can't be read as a CSV.")
    head = [_name(h) for h in table[0]] if table else []
    col = lambda *names: next((head.index(n) for n in names if n in head), None)
    c, i, s = col("customer", "customer name"), col("upc / item number", "item number", "upc", "item"), col("label size", "size")
    if c is None or i is None:
        raise ProofError("The first row needs the headings Customer and UPC / Item Number. Label Size is optional.")
    cell = lambda r, k: r[k].strip() if k is not None and k < len(r) else ""
    out = []
    for n, r in enumerate(table[1:], 2):
        if any(x.strip() for x in r):
            item = cell(r, i)
            if len(item) > 2 and item.startswith("'"):   # our own reports write ' before a sign so Excel keeps it as text
                item = item[1:]
            if "E+" in item.upper() and item.upper().replace("E+", "").replace(".", "").isdigit():
                raise ProofError(f"Row {n}: Excel has shortened the item number to {item}. Format that column as Text and save the CSV again.")
            out.append({"row": n, "customer": cell(r, c), "item": item, "label_size": cell(r, s)})
    if not out:
        raise ProofError("There are no items in that file.")
    return out


def untrack(conn, tracked_id, who, now):
    t = conn.execute("SELECT * FROM proof_tracked WHERE id=?", (tracked_id,)).fetchone()
    if not t:
        raise ProofError("That item is no longer tracked.", 404)
    r = next(r for r in rows(conn, now.date()) if r["tracked_id"] == tracked_id)
    if r["proof_id"]:                            # its proof exists now, so the follow-up stays with the proof
        conn.execute("UPDATE OR IGNORE proof_followups SET proof_id=?, tracked_id=NULL WHERE tracked_id=?", (r["proof_id"], tracked_id))
    conn.execute("DELETE FROM proof_followups WHERE tracked_id=?", (tracked_id,))
    conn.execute("DELETE FROM proof_tracked WHERE id=?", (tracked_id,))
    _note(conn, "Stopped tracking", now, who, t)
    PLIB.log(conn, "tracked", now, None, None, who, f"Stopped tracking {t['customer']} {t['item']}")


def record_approval(conn, version_id, on, by, reference, who, now):
    """Write down the approval an approved proof already had, usually one from the old registry. It doesn't renew it:
    the artwork and the approval both have to be in date."""
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That version no longer exists.", 404)
    if v["state"] != "approved":
        raise PLIB._stale(v)
    if v["approved_on"]:
        raise ProofError("This proof already has its approval on record. A renewal needs a new version.", 409)
    on, by, reference = _line(on, 10, "The date"), _line(by, 80, "The name"), _line(reference, 200, "The reference")
    d = RENEW.parse(on)
    if not d or d.isoformat() != on or d > now.date():
        raise ProofError("Enter the date the customer approved it. It can't be in the future.")
    r = RENEW.assess({**dict(v), "approved_on": on}, now)
    if r["status"] == "check":
        raise ProofError("The approval can't be before the date of the artwork. Check that it is for this exact PDF.")
    if r["status"] == "required":
        raise ProofError("This proof is over two years old, so it needs a new version and a new approval.")
    if not conn.execute("UPDATE proof_versions SET approved_on=?, approved_by=?, approval_ref=? WHERE id=? AND state='approved' "
                        "AND approved_on IS NULL", (on, by or None, reference or None, version_id)).rowcount:
        raise PLIB._lost_race(conn, version_id)
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (PLIB._ts(now), v["proof_id"]))
    PLIB.log(conn, "documented", now, v["proof_id"], version_id, who, f"Approved {on}" + (f" by {by}" if by else ""))


# --- reports ------------------------------------------------------------------------------------------------------

def _csv(head, body):
    """A CSV Excel opens as typed: a cell starting like a formula gets an apostrophe."""
    def safe(v):
        s = "" if v is None else str(v)
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(head)
    w.writerows([safe(v) for v in r] for r in body)
    return f.getvalue().encode("utf-8-sig")


def report_age(conn, now):
    """How old each approved proof's artwork is."""
    out = []
    for v in conn.execute("""SELECT p.customer, p.item, p.description, p.label_size, v.* FROM proofs p JOIN proof_versions v ON v.id=(
                                 SELECT id FROM proof_versions WHERE proof_id=p.id AND state='approved' ORDER BY n DESC LIMIT 1)
                              ORDER BY p.customer COLLATE NOCASE, p.item COLLATE NOCASE"""):
        r, made = RENEW.assess(v, now), RENEW.parse(v["proof_date"]) or RENEW.parse(v["created_at"])
        out.append([v["customer"], v["item"], v["description"], PLIB.shown_size(v["label_size"]), v["pf_number"], made,
                    (now.date() - made).days if made else "", v["approved_on"], v["approval_ref"], r["label"], r["due"], r["days"]])
    out.sort(key=lambda r: str(r[5] or ""))
    return _csv(["Customer", "UPC / Item Number", "Description", "Label Size", "Proof ID", "Proof date", "Age in days", "Approved on",
                 "Approval reference", "Renewal", "Renew by", "Days left"], out)


def report_coverage(conn, now):
    """What is missing: proofs with no approval, approved ones whose PDF is gone or out of date, tracked items with no proof."""
    paths = {v["proof_id"]: v["pdf_path"] for v in conn.execute("SELECT proof_id, pdf_path FROM proof_versions WHERE state='approved' ORDER BY n")}
    out = []
    for r in rows(conn, now.date()):
        s, path = r["renewal"]["status"], paths.get(r["proof_id"])
        pdf = "" if s == "waiting" or not r["proof_id"] else "Found" if path and os.path.isfile(path) else "Missing" if path else "None filed"
        problems = [pdf == "Missing" and "PDF not at its saved path", pdf == "None filed" and "No PDF", s != "current" and r["renewal"]["label"]]
        out.append([r["customer"], r["item"], r["label_size"], r["pf_number"], "Yes" if r["tracked_id"] else "", pdf,
                    "; ".join(p for p in problems if p) or "OK", r["renewal"]["due"], path])
    out.sort(key=lambda r: (r[6] == "OK", r[0].lower(), r[1]))
    return _csv(["Customer", "UPC / Item Number", "Label Size", "Proof ID", "Tracked", "PDF", "Result", "Renew by", "PDF path"], out)


def report_followups(conn, now, q="", scope="actions"):
    out = []
    for r in listing(conn, now, q, scope)[0]:
        f, n = r["followup"] or {}, r["renewal"]
        out.append([r["customer"], r["item"], r["description"], r["label_size"], r["pf_number"], n["label"], n["due"], n["days"],
                    f.get("status"), f.get("owner"), f.get("next_date"), f.get("note"), f.get("updated_by"), f.get("updated_at")])
    return _csv(["Customer", "UPC / Item Number", "Description", "Label Size", "Proof ID", "Renewal", "Renew by", "Days left",
                 "Follow-up", "Owner", "Next follow-up", "Note", "Updated by", "Updated"], out)


def report_history(conn, now):
    return _csv(["When", "What", "Customer", "UPC / Item Number", "Label Size", "Status", "Owner", "Next follow-up", "Note", "By"],
                [tuple(r)[1:] for r in conn.execute("SELECT * FROM proof_followup_log ORDER BY id DESC")])
