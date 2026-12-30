"""
customer_page.py: everything on record for one customer, for the Customer page
==============================================================================
Reads only. A customer is a name typed on jobs and proofs, so names count as the same one whatever the capitals,
punctuation or Inc. / LLC at the end (proof_library.customer_key), and so do names a person joined. Templates have no customer on record: a template is
theirs when its file name starts with their name, when it is filed under them, or when one of their jobs copied it.
"""
import json
import re

from jobmanager import customer_names as NAMES
from jobmanager import template_groups as TGROUPS
from jobmanager.proofs import proof_library as PLIB

CLOSED = ("Complete", "Cancelled")
# The day a job was finished with. Old imported jobs can have none of the first two.
ENDED = "COALESCE(completed_at, archived_at, updated_at, created_at)"
_JOB_COPY = re.compile(r"^\s*JOB-\d+\s*-\s*", re.I)          # a job's copy: "JOB-0104 - Acme - 0123.btw"


def same(a, b):
    a, b = str(a or "").strip(), str(b or "").strip()
    ka, kb = PLIB.customer_key(a), PLIB.customer_key(b)
    return bool(ka and ka == kb) or bool(a) and a.casefold() == b.casefold()


def family(name, every):
    """Every name of this customer: the ones that are the same but for capitals and Inc. / LLC, and the ones a person
    joined to any of them (customer_names.py)."""
    found, pool = [name], list(dict.fromkeys([*every, *NAMES.lookup().values()]))
    for w in found:                                      # grows while it runs
        found += [n for n in dict.fromkeys([*NAMES.spellings(w), *(p for p in pool if same(p, w))]) if n not in found]
    return found


def names(conn):
    """{customer name as typed: how many jobs}, with the names only proofs use at 0."""
    out = {r[0]: r[1] for r in conn.execute("SELECT customer, COUNT(*) FROM jobs WHERE customer IS NOT NULL GROUP BY customer")}
    for r in conn.execute("SELECT DISTINCT customer FROM proofs WHERE customer IS NOT NULL"):
        out.setdefault(r[0], 0)
    return out


def jobs(conn, spelled, past_limit):
    """(ids of open jobs, ids of the newest past jobs, how many past jobs in all, day of the last one)."""
    mine = "customer IN (SELECT value FROM json_each(?))"
    is_open = f"archived_at IS NULL AND status NOT IN ({','.join('?' * len(CLOSED))})"
    who = json.dumps(spelled)
    active = [r[0] for r in conn.execute(f"SELECT id FROM jobs WHERE {mine} AND {is_open}", (who, *CLOSED))]
    total, last = conn.execute(f"SELECT COUNT(*), MAX({ENDED}) FROM jobs WHERE {mine} AND NOT ({is_open})", (who, *CLOSED)).fetchone()
    past = [r[0] for r in conn.execute(f"SELECT id FROM jobs WHERE {mine} AND NOT ({is_open}) ORDER BY {ENDED} DESC, id DESC LIMIT ?",
                                       (who, *CLOSED, past_limit))]
    return active, past, total, last


def proof_ids(conn, spelled):
    """Their own proofs, then the proofs their jobs use that are filed under another name: one chosen for a job, or one
    for the job's UPC when they have none of their own for it."""
    rows = [dict(r) for r in conn.execute("SELECT id, customer, item FROM proofs")]
    own = [p for p in rows if any(same(p["customer"], s) for s in spelled)]
    covered = {PLIB.upc_key(p["item"]) for p in own}
    chosen, upcs = set(), set()
    for j in conn.execute("SELECT DISTINCT upc, proof_id FROM jobs WHERE customer IN (SELECT value FROM json_each(?))", (json.dumps(spelled),)):
        if j["proof_id"]:
            chosen.add(j["proof_id"])
        elif PLIB.upc_key(j["upc"]):
            upcs.add(PLIB.upc_key(j["upc"]))
    mine = {p["id"] for p in own}
    upcs -= covered
    return mine | {p["id"] for p in rows if p["id"] in chosen or PLIB.upc_key(p["item"]) in upcs}


def job_templates(conn, spelled):
    """{file name, lower case: how many of their jobs copied that template}."""
    out = {}
    for r in conn.execute("SELECT template_path FROM jobs WHERE customer IN (SELECT value FROM json_each(?)) AND template_path != ''",
                          (json.dumps(spelled),)):
        base = _JOB_COPY.sub("", re.split(r"[\\/]", r[0])[-1]).lower()
        out[base] = out.get(base, 0) + 1
    return out


def _starts(words, key):
    """Do the first words of a file name spell this customer? "Acme Apparel", "Acme_Apparel" and "AcmeApparel" all do."""
    joined = ""
    for w in words:
        joined += w
        if len(joined) >= len(key):
            return joined == key
    return False


def templates(rows, spelled, used, everyone):
    """The rows of the template index that belong to this customer, newest first, each with `their_jobs` and `older`.
    everyone: every customer name on record, so "Bayer" doesn't get the files of "Bayer Monsanto"."""
    keys = {PLIB.customer_key(s) for s in spelled} - {""}
    longer = {k for k in map(PLIB.customer_key, everyone) if k not in keys and any(k.startswith(m) for m in keys)}
    groups, out = TGROUPS.by_label(rows), []
    for r in rows:
        n = used.get(re.split(r"[\\/]", r["file_path"])[-1].lower(), 0)
        words = re.findall(r"[^\W_]+", _JOB_COPY.sub("", r["name"] or "").lower())
        named = any(_starts(words, k) for k in keys) and not any(_starts(words, k) for k in longer)
        if n or named or any(same(TGROUPS.customer(r["name"], r["folder"]), s) for s in spelled):
            out.append({"id": r["id"], "name": r["name"], "folder": r["folder"], "modified": r["file_mtime"],
                        "their_jobs": n, "older": TGROUPS.newer(r, groups) is not None})
    return sorted(out, key=lambda t: (t["modified"] or "", t["id"]), reverse=True)
