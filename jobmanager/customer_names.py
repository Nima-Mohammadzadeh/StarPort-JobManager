"""
customer_names.py: one name per customer
=========================================
Customer names that a person said are the same company, and the one name to use from then on. Nothing is joined without
a person choosing it, and a join can be undone. Jobs, proofs, templates and folders keep the name they were given: only
how a name is looked up changes, so an undo has nothing to put back.

    current(name)      the name to use from now on: the chosen one, or the name itself
    spellings(name)    every name joined with it, itself included, to look up older jobs and proofs
    same(a, b)         are these two names one customer

    customer_names     one row per choice: name goes by goes_by. joined=0: a person said these two are different. An undone
                       row stays, marked, so a restore can't bring it back.

The table is made at every start, so it takes no database version number. The joins are kept in memory (load), so the
functions above need no connection and are cheap to call for every row of a list.
"""
import re


class NameProblem(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS customer_names (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, goes_by TEXT NOT NULL, joined INTEGER NOT NULL,
        set_by TEXT, set_at TEXT NOT NULL, undone_by TEXT, undone_at TEXT)""")


def flat(name):
    """A name as it is looked up: capitals and extra spaces don't matter. templates/index.html has the same rule (custNow)."""
    return " ".join(str(name or "").split()).lower()


# ── The joins, in memory ─────────────────────────────────────────────────────
class _Joins:
    def __init__(self, rows=()):
        self.goes_by, self.written = {}, {}            # joined to another name; the same name with other capitals
        self.typed = []
        for r in rows:
            (self.written if flat(r["name"]) == flat(r["goes_by"]) else self.goes_by)[flat(r["name"])] = r["goes_by"]
            self.typed += [r["name"], r["goes_by"]]
        self.groups = {}
        for n in dict.fromkeys(self.typed):
            self.groups.setdefault(flat(self.current(n)), []).append(n)

    def current(self, name):
        seen = set()
        while flat(name) in self.goes_by and flat(name) not in seen:
            seen.add(flat(name))
            name = self.goes_by[flat(name)]
        return self.written.get(flat(name), name)


_NOW = _Joins()


def load(conn):
    global _NOW
    init_schema(conn)
    _NOW = _Joins(conn.execute("SELECT name, goes_by FROM customer_names WHERE joined=1 AND undone_at IS NULL ORDER BY id").fetchall())


def current(name):
    return _NOW.current(name)


def spellings(name):
    """The chosen name first. Compare them with flat()."""
    now = _NOW
    return list(dict.fromkeys([now.current(name), *now.groups.get(flat(now.current(name)), []), name]))


def same(a, b):
    return bool(flat(a)) and flat(current(a)) == flat(current(b))


def holding(word):
    """Joined names to look for when someone searches for this word: all of a customer's names when one of them has it."""
    word = word.lower()
    return [n for g in _NOW.groups.values() if any(word in x.lower() for x in g) for n in g]


def on_jobs(conn, names):
    """These names as they are written on jobs, for an IN (...) in SQL."""
    want = {flat(n) for n in names}
    return [r[0] for r in conn.execute("SELECT DISTINCT customer FROM jobs") if flat(r[0]) in want] if want else []


def once(names):
    """These names with joined ones replaced by the chosen one, each once, A to Z."""
    out = {}
    for n in names:
        n = current(str(n or "").strip())
        if n:
            out.setdefault(flat(n), n)
    return sorted(out.values(), key=str.lower)


def lookup():
    """{joined name, as flat() has it: the name to use}, for the page."""
    now = _NOW
    return {k: now.current(k) for k in [*now.goes_by, *now.written]}


# ── Choosing ─────────────────────────────────────────────────────────────────
def _tidy(name, known=()):
    """The name without extra spaces, written as it is on record when it is there."""
    name = " ".join(str(name or "").split())
    if not name:
        raise NameProblem("Enter both names.")
    if len(name) > 120:
        raise NameProblem("That name is too long.")
    known = [" ".join(k.split()) for k in known if flat(k) == flat(name)]
    return name if name in known or not known else known[0]


def join(conn, name, goes_by, who, ts, known, has_sheet):
    """name goes by goes_by from now on. known: every name on record. has_sheet(name): it has its own data sheet, and
    those numbers belong to that name. Call with the write lock held; the caller commits and loads."""
    known = list(known)
    name, goes_by = _tidy(name, known), _tidy(goes_by, known)
    if not who:
        raise NameProblem("Enter your name.")
    load(conn)                                                   # another PC may have joined them a moment ago
    if name == goes_by:
        raise NameProblem("Those are the same name.")
    if not any(flat(k) == flat(name) for k in known):
        raise NameProblem(f"No job, proof or customer list has the name {name}. Check the spelling.")
    for n, other in ((name, goes_by), (goes_by, name)):
        if flat(current(n)) != flat(n):
            raise NameProblem(f"{n} is already joined to {current(n)}." + ("" if flat(current(n)) == flat(other) else f" Use {current(n)} here, or undo that first."), 409)
    if flat(name) == flat(goes_by):
        if current(name) == goes_by:
            raise NameProblem(f"{goes_by} is already the name in use.", 409)
        conn.execute("UPDATE customer_names SET undone_by=?, undone_at=? WHERE joined=1 AND undone_at IS NULL AND lower(name)=lower(?) AND lower(goes_by)=lower(?)",
                     (who, ts, name, name))                      # one choice of capitals at a time
    elif has_sheet(name):
        raise NameProblem(f"{name} has its own data sheet, and its numbers stay with that name. "
                          + ("Both names have one, so they can't be joined." if has_sheet(goes_by) else f"Use {name} as the name to keep."), 409)
    conn.execute("INSERT INTO customer_names (name, goes_by, joined, set_by, set_at) VALUES (?,?,1,?,?)", (name, goes_by, who, ts))


def keep_apart(conn, a, b, who, ts):
    """These two are different customers: don't suggest them again."""
    a, b = _tidy(a), _tidy(b)
    if not who:
        raise NameProblem("Enter your name.")
    if a == b or same(a, b):
        raise NameProblem(f"{a} and {b} are one customer now. Undo the join first.", 409)
    if frozenset((a, b)) not in _apart(conn):
        conn.execute("INSERT INTO customer_names (name, goes_by, joined, set_by, set_at) VALUES (?,?,0,?,?)", (a, b, who, ts))


def undo(conn, row_id, who, ts):
    if not who:
        raise NameProblem("Enter your name.")
    r = conn.execute("SELECT * FROM customer_names WHERE id=?", (row_id,)).fetchone()
    if not r:
        raise NameProblem("That is not on the list any more.", 404)
    if not conn.execute("UPDATE customer_names SET undone_by=?, undone_at=? WHERE id=? AND undone_at IS NULL", (who, ts, row_id)).rowcount:
        raise NameProblem("Someone has already undone that.", 409)
    return dict(r)


def _apart(conn):
    return {frozenset((r["name"], r["goes_by"])) for r in conn.execute("SELECT name, goes_by FROM customer_names WHERE joined=0 AND undone_at IS NULL")}


def chosen(conn):
    """What people chose and can undo, the latest first."""
    return [dict(r) for r in conn.execute("SELECT id, name, goes_by, joined, set_by, set_at FROM customer_names WHERE undone_at IS NULL ORDER BY id DESC")]


# ── Names that look like the same company ────────────────────────────────────
def _near(a, b, most):
    """Are these at most `most` letters apart (missing, extra, wrong or swapped)?"""
    if abs(len(a) - len(b)) > most:
        return False
    before, row = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            v = min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y))
            if before and j > 1 and x == b[j - 2] and a[i - 2] == y:
                v = min(v, before[j - 2] + 1)
            new.append(v)
        if min(new) > most:
            return False
        before, row = row, new
    return row[-1] <= most


SPELLING, TYPO, LONGER = "Same name, written two ways", "Nearly the same spelling", "One name is the start of the other"


def _alike(a, b):
    """Why two names look like one company, or None. a, b: (words, key, digits, letters) from _parts()."""
    if a[1] == b[1]:
        return SPELLING if a[1] else None
    size = min(len(a[1]), len(b[1]))
    most = 0 if size < 5 or a[2] != b[2] else 2 if size >= 9 else 1
    if most and len(a[3] ^ b[3]) <= 2 * most and _near(a[1], b[1], most):       # the letters first: far quicker
        return TYPO                                              # digits must be equal: Plant 1 is not Plant 2
    short, long = sorted((a[0], b[0]), key=len)
    return LONGER if len(short) < len(long) and long[:len(short)] == short and len("".join(short)) >= 3 else None


def _parts(name):
    from jobmanager.proofs import proof_library as PLIB          # it needs this module first
    key = PLIB.customer_key(name)
    words, joined = [], ""
    for w in re.findall(r"[^\W_]+", name.lower()):               # the words of the key, so without Inc. / LLC at the end
        if len(joined) < len(key):
            words.append(w); joined += w
    return words, key, re.findall(r"\d+", key), set(key)


def suggestions(conn, counts, others, has_sheet):
    """Pairs of names that look like the same company, the surest first. counts: {name on jobs or proofs: jobs};
    others: names only the customer list or the job folders have. A pair needs at least one name in use."""
    used = {}
    for n, jobs in counts.items():
        n = current(" ".join(str(n or "").split()))
        if n:
            used[n] = used.get(n, 0) + jobs
    have = {flat(n) for n in used}
    pool = [(n, _parts(n), True) for n in used]
    pool += [(n, _parts(n), False) for n in {flat(current(o)): current(o) for o in others}.values() if flat(n) not in have]
    apart, out = _apart(conn), []
    rank = [SPELLING, TYPO, LONGER]
    for i, (a, pa, in_use) in enumerate(pool):
        if not in_use:
            break                                                # only names in use come first in a pair
        for b, pb, _ in pool[i + 1:]:
            why = _alike(pa, pb)
            if not why or frozenset((a, b)) in apart:
                continue
            sheets = [has_sheet(a), has_sheet(b)]
            if all(sheets):
                continue                                         # they can't be joined either way
            pair = [{"name": n, "jobs": used.get(n, 0), "can_keep": not s} for n, s in ((a, sheets[1]), (b, sheets[0]))]
            pair.sort(key=lambda p: (-p["jobs"], p["name"]))
            out.append({"why": why, "names": pair})
    return sorted(out, key=lambda s: (rank.index(s["why"]), -s["names"][0]["jobs"], s["names"][0]["name"].lower(), s["names"][1]["name"].lower()))


def restore(cur, new):
    """For restore_backup.py: every choice here now, plus what only the backup has."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='customer_names'").fetchone():
        return
    cols = "name, goes_by, joined, set_by, set_at, undone_by, undone_at"
    for r in cur.execute(f"SELECT {cols} FROM customer_names ORDER BY id").fetchall():
        new.execute("DELETE FROM customer_names WHERE name=? AND goes_by=? AND joined=? AND set_at=?", (r[0], r[1], r[2], r[4]))
        new.execute(f"INSERT INTO customer_names ({cols}) VALUES (?,?,?,?,?,?,?)", tuple(r))
