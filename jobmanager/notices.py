"""
notices.py: a line from the lead that shows at the top of every PC until a set time
===================================================================================
One row in `notices` per notice and one in `notice_seen` per person who pressed Got it. Nobody signs in, so a person is
the name set on a PC. A notice is never changed or deleted: Take down ends it early, and the list keeps the last ones.

The page hears about notices from /api/stamp, which it asks every 15 seconds.
The tables are made at every start, so they take no database version number.
"""
from datetime import datetime, timedelta

NAME_MAX, TEXT_MAX = 40, 160          # one line on a tablet or two
SHOWN_MAX = 3                         # at once: more than this and nobody reads them
DAYS_MAX = 60
ACTIVE_DAYS = 14                      # someone who did something in the app this recently is expected to see it
EARLIER = 10


class NoticeError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, posted_by TEXT NOT NULL, posted_at TEXT NOT NULL,
        until TEXT NOT NULL, ended_by TEXT, ended_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS notice_seen (
        notice_id INTEGER NOT NULL REFERENCES notices(id) ON DELETE CASCADE, name_key TEXT NOT NULL, name TEXT NOT NULL,
        seen_at TEXT NOT NULL, PRIMARY KEY (notice_id, name_key))""")


def _line(v):
    return " ".join(str(v or "").split())


def _name(v):
    return _line(v)[:NAME_MAX].strip()


def _key(name):
    return _name(name).casefold()


def _text(ts):
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def _showing(conn, now):
    return [dict(r) for r in conn.execute("SELECT * FROM notices WHERE ended_at IS NULL AND until > ? ORDER BY id DESC", (_text(now),))]


def _seen(conn, nid):
    return [dict(r) for r in conn.execute("SELECT name, seen_at FROM notice_seen WHERE notice_id=? ORDER BY seen_at, name_key", (nid,))]


def showing(conn, now):
    """What every page shows now, newest first."""
    return [{"id": n["id"], "body": n["body"], "by": n["posted_by"], "until": n["until"],
             "seen": [s["name"] for s in _seen(conn, n["id"])]} for n in _showing(conn, now)]


def _people(conn, encoders, upto):
    """Who a notice is for: the names in Settings > Encoder names, and everyone who did something in the two weeks before."""
    after = _text(datetime.strptime(upto, "%Y-%m-%d %H:%M:%S") - timedelta(days=ACTIVE_DAYS))
    rows = conn.execute("""SELECT actor FROM activity WHERE ts > ? AND ts <= ? AND actor IS NOT NULL AND actor NOT IN ('Import', 'System')
                           GROUP BY actor ORDER BY MAX(ts) DESC""", (after, upto))
    out = {}
    for name in [*encoders, *(r[0] for r in rows)]:
        if _key(name):
            out.setdefault(_key(name), _name(name))
    return out


def listing(conn, encoders, now):
    """For Settings > Notices: the ones showing and the last ones that ended, each with who pressed Got it and who hasn't."""
    on = _showing(conn, now)
    ids = {n["id"] for n in on}
    ended = [dict(r) for r in conn.execute("SELECT * FROM notices ORDER BY id DESC LIMIT ?", (EARLIER + len(on),)) if r["id"] not in ids][:EARLIER]
    for n in on + ended:
        n["seen"] = _seen(conn, n["id"])
        done = {_key(s["name"]) for s in n["seen"]} | {_key(n["posted_by"])}
        upto = _text(now) if n["id"] in ids else n["ended_at"] or n["until"]
        n["waiting"] = sorted((v for k, v in _people(conn, encoders, upto).items() if k not in done), key=str.casefold)
    return {"showing": on, "earlier": ended}


def post(conn, body, until, who, now):
    body, who = _line(body), _name(who)
    if not body:
        raise NoticeError("Write the notice first.")
    if len(body) > TEXT_MAX:                      # never cut short: that could change what it says
        raise NoticeError(f"That notice is too long. Keep it under {TEXT_MAX} characters.")
    if not who:
        raise NoticeError("Enter your name, so people know who it is from.")
    try:
        end = datetime.fromisoformat(str(until or "").strip())
        if end.tzinfo:
            raise ValueError
    except ValueError:
        raise NoticeError("Choose the day and time it stops showing.") from None
    if end <= now:
        raise NoticeError("That time has already passed. Choose a later one.")
    if end > now + timedelta(days=DAYS_MAX):
        raise NoticeError(f"Choose a time in the next {DAYS_MAX} days.")
    on = _showing(conn, now)
    if any(n["body"].casefold() == body.casefold() for n in on):
        raise NoticeError("That notice is already showing.", 409)
    if len(on) >= SHOWN_MAX:
        raise NoticeError(f"{SHOWN_MAX} notices are showing already. Take one down first.", 409)
    nid = conn.execute("INSERT INTO notices (body, posted_by, posted_at, until) VALUES (?,?,?,?)",
                       (body, who, _text(now), _text(end))).lastrowid
    return _get(conn, nid)


def _get(conn, nid):
    r = conn.execute("SELECT * FROM notices WHERE id=?", (nid,)).fetchone()
    if not r:
        raise NoticeError("That notice was not found.", 404)
    return dict(r)


def got_it(conn, nid, who, now):
    """Counts once per name, however it is typed. The first time stays."""
    who = _name(who)
    if not who:
        raise NoticeError("Enter your name.")
    _get(conn, nid)
    conn.execute("INSERT OR IGNORE INTO notice_seen (notice_id, name_key, name, seen_at) VALUES (?,?,?,?)", (nid, _key(who), who, _text(now)))


def take_down(conn, nid, who, now):
    """The notice, or None when it had already stopped showing."""
    who = _name(who)
    if not who:
        raise NoticeError("Enter your name.")
    n = _get(conn, nid)
    changed = conn.execute("UPDATE notices SET ended_by=?, ended_at=? WHERE id=? AND ended_at IS NULL AND until > ?",
                           (who, _text(now), nid, _text(now))).rowcount
    return n if changed else None


def restore(cur, new):
    """Restoring a backup: what is here now wins, so a notice taken down since does not come back. Ones only the backup has are kept."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE name='notices'").fetchone():
        return
    for n in cur.execute("SELECT * FROM notices ORDER BY id").fetchall():
        old = new.execute("SELECT id FROM notices WHERE posted_at=? AND posted_by=? AND body=?", (n["posted_at"], n["posted_by"], n["body"])).fetchone()
        if old:
            nid = old["id"]
            new.execute("UPDATE notices SET until=?, ended_by=?, ended_at=? WHERE id=?", (n["until"], n["ended_by"], n["ended_at"], nid))
        else:
            nid = new.execute("INSERT INTO notices (body, posted_by, posted_at, until, ended_by, ended_at) VALUES (?,?,?,?,?,?)",
                              (n["body"], n["posted_by"], n["posted_at"], n["until"], n["ended_by"], n["ended_at"])).lastrowid
        for s in cur.execute("SELECT * FROM notice_seen WHERE notice_id=?", (n["id"],)).fetchall():
            new.execute("INSERT OR IGNORE INTO notice_seen (notice_id, name_key, name, seen_at) VALUES (?,?,?,?)",
                        (nid, s["name_key"], s["name"], s["seen_at"]))
