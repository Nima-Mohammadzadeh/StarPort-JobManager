"""
proof_todo.py: what the Proofs page is working on
=================================================
Worked out from the database on every request: open jobs that need a proof, drafts, and proofs waiting for approval.
A job and a proof belong together when their UPC is the same. Customer names often differ, so they aren't compared.
"""
import json
from datetime import timedelta

from jobmanager.proofs import proof_asks as ASKS
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs.proof_library import upc_key as _key
from jobmanager.attention import OPEN, due_iso

SLOW_DAYS = 5          # with the customer longer than this turns amber
SOON_DAYS = 2          # a draft needed today or within this many days turns amber
_WAITING = {"nsDesc": "description", "nsItem": "item number", "nsUpc": "UPC / EAN", "nsPlen": "company prefix",
            "nsPfx": "EPC prefix"}


def _jobs_by_upc(conn, today):
    """{UPC, or ("id", the proof chosen for it): its open jobs, the earliest due first}."""
    out = {}
    for j in conn.execute(f"SELECT * FROM jobs j WHERE {OPEN} ORDER BY id"):
        k = ("id", j["proof_id"]) if j["proof_id"] else _key(j["upc"])
        if k:
            due = due_iso(j["due_date"])
            out.setdefault(k, []).append({"job": j, "due": due, "late": bool(due and due < today)})
    for rows in out.values():
        rows.sort(key=lambda r: r["due"] or "9999")
    return out


def _due_facts(row):
    if not row:
        return {"job_id": None, "ticket": None, "due": None, "late": False}
    j = row["job"]
    return {"job_id": j["id"], "ticket": j["job_ticket"] or j["job_number"], "due": row["due"], "late": row["late"]}


def job_facts(j):
    """What the builder starts from, named like a proof's own details."""
    width, height = PLIB.plain_size(j["label_size"]) or (None, None)
    return {"customer": j["customer"], "kind": "upc" if j["upc"] else "item", "item": (j["upc"] or "").strip(), "description": j["title"],
            "client_item_code": j["part_number"], "width": width, "height": height,
            "inlay": j["inlay_type"], "serial": str(j["start_serial"]) if j["start_serial"] else None,
            "epc_filter": j["epc_filter"]}


def _checks(text):
    try:
        return json.loads(text or "{}") or {}
    except ValueError:
        return {}


def todo(conn, now):
    today, soon = f"{now:%Y-%m-%d}", f"{now + timedelta(days=SOON_DAYS):%Y-%m-%d}"
    jobs = _jobs_by_upc(conn, today)
    covered = {_key(r["item"]) for r in conn.execute(
        "SELECT item FROM proofs p WHERE EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state != 'superseded')")}
    need = []
    for k, rows in jobs.items():
        rows = [r for r in rows if r["job"]["proof_status"] in ("missing", "unapproved")]
        if rows and not isinstance(k, tuple) and k not in covered:
            j = rows[0]["job"]
            need.append({**_due_facts(rows[0]), "jobs": len(rows), "customer": j["customer"], "description": j["title"],
                         "label_size": PLIB.shown_size(j["label_size"]), "proof": job_facts(j)})
    drafts, awaiting = [], []
    for p in conn.execute(f"""SELECT b.id, b.customer, b.item, b.description, b.label_size, b.pending_n AS n, b.pending_state, b.updated_at, b.versions,
                                     v.id AS version_id, v.made_by, v.asked_by, v.needed_by, v.request, json_extract(v.spec, '$.checks') AS checks, v.spec IS NOT NULL AS has_label,
                                     COALESCE((SELECT MAX(ts) FROM proof_log WHERE version_id=v.id AND kind='pdf'), v.created_at) AS since
                                FROM ({PLIB._BASE}) b JOIN proof_versions v ON v.proof_id=b.id AND v.n=b.pending_n
                               WHERE b.pending_state IN ('draft','awaiting')"""):
        row = {k: p[k] for k in ("id", "customer", "item", "description", "n", "version_id", "versions", "asked_by", "needed_by", "request")}
        rows = sorted(jobs.get(("id", p["id"]), []) + jobs.get(_key(p["item"]), []), key=lambda r: r["due"] or "9999")
        row.update(_due_facts(rows[0] if rows else None), label_size=PLIB.shown_size(p["label_size"]))
        row["asks"] = [{"body": a["body"], "done": bool(a["done_at"])} for a in ASKS.current(conn, p["id"])]
        if p["pending_state"] == "draft":
            checks = _checks(p["checks"])
            when = min((d for d in (row["needed_by"], row["due"]) if d), default=None)
            drafts.append({**row, "when": when, "late": bool(when and when < today), "soon": bool(when and today <= when <= soon), "since": p["updated_at"], "by": p["made_by"], "waiting": [n for k, n in _WAITING.items() if checks.get(k)]})
        else:
            days = max(0, (now.date() - type(now).strptime(p["since"][:10], "%Y-%m-%d").date()).days)
            awaiting.append({**row, "has_label": bool(p["has_label"]), "since": p["since"], "days": days, "slow": days > SLOW_DAYS})
    need.sort(key=lambda r: (r["due"] or "9999", str(r["ticket"])))
    drafts.sort(key=lambda r: (r["when"] or "9999", r["since"]))
    awaiting.sort(key=lambda r: r["since"])
    return {"need": need, "drafts": drafts, "awaiting": awaiting, "total": len(need) + len(drafts) + len(awaiting)}
