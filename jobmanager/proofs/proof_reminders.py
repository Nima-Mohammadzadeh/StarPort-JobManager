"""
proof_reminders.py: the reminder email for a proof the customer owes an answer on
=================================================================================
A person sends it from their own mail and says so here, or Job Manager sends it (mailer.py) to the addresses in Settings.
Either way the follow-up moves on. What can be chased is decided in proof_followups (_chase).
"""
import os
import re
import threading
from datetime import timedelta

from jobmanager.proofs import proof_followups as FOLLOW
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs import proof_renewals as RENEW
from jobmanager.proofs.proof_library import ProofError
from jobmanager import mailer
from jobmanager.proof_todo import SLOW_DAYS

AGAIN_DAYS = 3
AUTO_HOUR = 8                                    # automatic reminders go out on weekdays from this hour
AUTO_LIMIT = 20                                  # and at most this many a day, so an old backlog can't flood anyone
PDF_LIMIT = 10_000_000                           # a larger PDF is left off the email
SENDING = threading.Lock()                       # one email at a time, so two presses can't send the same one twice
AUTO = "Job Manager"                             # who sent an automatic one
SENT = "Reminder sent"                           # its event in the follow-up history
STATUS = {"approval": "Awaiting approval", "renewal": "Awaiting approval", "confirm": "Awaiting approval", "artwork": "Proof requested"}


def clean_to(text):
    """The addresses typed in Settings, one spelling: "a@x.com; b@x.com". Outlook wants the semicolon."""
    if text is not None and not isinstance(text, str):
        raise ValueError("The reminder addresses must be text")
    found = [a for a in re.split(r"[\s,;]+", text or "") if a]
    for a in found:
        name, _, site = a.partition("@")
        if len(a) > 254 or not name or set(a) & set("<>()\"'&?=%#") or "@" in site or "." not in site or "" in site.split("."):
            raise ValueError(f"{a[:80]} is not an email address")
    if len(found) > 20:
        raise ValueError("Up to 20 reminder addresses can be saved")
    return "; ".join(dict.fromkeys(found))


def _long(d):
    return f"{d:%B} {d.day}, {d.year}"


def ask_again(today):
    """Three days on, or the Monday after when that is a weekend."""
    d = today + timedelta(days=AGAIN_DAYS)
    return d + timedelta(days=7 - d.weekday() if d.weekday() > 4 else 0)


def _version(conn, r):
    """The version the email is about: the one waiting for an answer, else the approved one. None for an item with no proof."""
    if not r["proof_id"]:
        return None
    if r["remind"] != "approval":
        return conn.execute("SELECT * FROM proof_versions WHERE id=?", (r["version_id"],)).fetchone()
    return conn.execute("""SELECT v.*, COALESCE((SELECT MAX(ts) FROM proof_log WHERE version_id=v.id AND kind='pdf'), v.created_at) AS since
                             FROM proof_versions v WHERE proof_id=? AND state='awaiting' ORDER BY n DESC LIMIT 1""", (r["proof_id"],)).fetchone()


def _words(r, v, today):
    """(subject, what we need and why, what to do) for one row of the follow-ups list."""
    name = r["description"] or r["item"]
    if r["remind"] == "approval":
        since = RENEW.parse(v["since"])
        days = (today - since).days if since else 0
        wait = f" It has been waiting for {days} day{'' if days == 1 else 's'}, since {_long(since)}." if days > 0 else ""
        return (f"Reminder: please approve the proof for {name} ({v['pf_number']})",
                f"We are still waiting for your approval of this proof before we can print.{wait}",
                "Please reply to say it is approved, or tell us what to change.")
    if r["remind"] == "renewal":
        due = RENEW.parse(r["renewal"]["due"])
        ends = f"ran out on {_long(due)}" if due <= today else f"runs out on {_long(due)}"
        return (f"Proof renewal for {name} ({v['pf_number']})",
                f"Our proofs are good for two years, and this one {ends}. We need a new approval from you before we print it after that date."
                if due > today else f"Our proofs are good for two years, and this one {ends}. We need a new approval from you before we can print it again.",
                "Please tell us if the label stays the same or what should change. We will then send you a new proof to approve.")
    if r["remind"] == "confirm":
        return (f"Please confirm your approval of the proof for {name} ({v['pf_number']})",
                "We have this proof on file, but not the date you approved it.",
                "Please reply to confirm that it is approved, and the date you approved it.")
    return (f"Artwork needed for {name}",
            "We don't have a proof for this item in this label size yet, and we need one before we can print." if r["renewal"]["status"] == "size"
            else "We don't have a proof for this item yet, and we need one before we can print.",
            "Please send us the artwork, or tell us what should be on the label.")


def _find(conn, proof_id, tracked_id, now):
    r = FOLLOW.find(conn, proof_id, tracked_id, now)
    if not r["remind"]:
        raise ProofError("There is nothing to remind the customer about here now. Reload the list.", 409)
    return r, _version(conn, r)


def write(conn, proof_id, tracked_id, now):
    """The email, and what the window needs to record that it was sent."""
    r, v = _find(conn, proof_id, tracked_id, now)
    today = now.date()
    subject, why, please = _words(r, v, today)
    facts = [("", r["description"] if r["description"] != r["item"] else None), ("Item: ", r["item"]), ("Label size: ", r["label_size"]),
             ("Proof number: ", v and v["pf_number"]), ("Version: ", v and v["n"] > 1 and v["n"])]
    last = conn.execute("SELECT ts, actor FROM proof_followup_log WHERE event=? AND customer=? AND item=? AND label_size IS ? ORDER BY id DESC LIMIT 1",
                        (SENT, r["customer"], r["item"], r["label_size"])).fetchone()
    return {"proof_id": r["proof_id"], "tracked_id": r["tracked_id"], "customer": r["customer"], "item": r["item"], "kind": r["remind"],
            "version_id": v["id"] if v else None, "rev": r["followup"]["rev"] if r["followup"] else 0,
            "subject": " ".join(subject.split()),
            "body": "\n\n".join(["Hi,", why, "\n".join(f"{k}{x}" for k, x in facts if x), please, "Thank you,"]),
            "next_date": ask_again(today).isoformat(), "last": dict(last) if last else None}


def check(conn, proof_id, tracked_id, d, now):
    """(row, version) when the reminder in d can still be sent. d: kind, version_id, rev and next_date."""
    r, v = _find(conn, proof_id, tracked_id, now)
    if (r["remind"], v["id"] if v else None) != (d.get("kind"), d.get("version_id")):
        raise ProofError("This proof changed after the reminder was written. Reload the list and check it.", 409)
    when = RENEW.parse(d.get("next_date"))
    if not when or when <= now.date():
        raise ProofError("Choose a day after today to ask again.")
    if (r["followup"]["rev"] if r["followup"] else 0) != d.get("rev", 0):
        raise ProofError("Someone else changed this follow-up just now. Reload it and try again.", 409)
    return r, v


def sent(conn, proof_id, tracked_id, d, who, now):
    """The reminder was sent: the follow-up moves to the next date. Its owner and note stay as they are."""
    r, _ = check(conn, proof_id, tracked_id, d, now)
    f = r["followup"] or {}
    FOLLOW.save(conn, proof_id, tracked_id, {"status": STATUS[r["remind"]], "owner": f.get("owner") or (who if who != AUTO else None), "next_date": d["next_date"],
                                             "note": f.get("note"), "rev": d.get("rev", 0)}, who, now, SENT)


def _pdf(v):
    try:
        if v and v["pdf_path"] and os.path.getsize(v["pdf_path"]) <= PDF_LIMIT:
            with open(v["pdf_path"], "rb") as f:
                return os.path.basename(v["pdf_path"]), f.read()
    except OSError:
        pass                                     # the share is away: the email still goes, without the PDF
    return None


def send(connect, proof_id, tracked_id, d, to, who, now):
    """Email it, then move the follow-up on. The database is not held while the mail server answers."""
    subject, body = d.get("subject"), d.get("body")
    if not (isinstance(subject, str) and subject.strip() and isinstance(body, str) and body.strip()):
        raise ProofError("The email needs a subject and a message.")
    if len(subject) > 300 or len(body) > 10_000:
        raise ProofError("The email is too long.")
    with SENDING:
        with connect() as conn:
            _, v = check(conn, proof_id, tracked_id, d, now)
        mailer.send(to, subject.strip(), body, _pdf(v))
        with connect() as conn:
            sent(conn, proof_id, tracked_id, d, who, now)
            conn.commit()


def due(conn, now):
    """What automatic sending chases today: follow-ups whose date has come, and proofs the customer has had for more than
    SLOW_DAYS days that nobody follows up yet. Not the rest of the list, which can hold hundreds of old proofs."""
    out = []
    for r in FOLLOW.rows(conn, now.date()):
        if not r["remind"]:
            continue
        since = None
        if r["remind"] == "approval" and not r["followup"]:
            since = RENEW.parse(_version(conn, r)["since"])
        if r["overdue"] or (since and (now.date() - since).days > SLOW_DAYS):
            out.append((r["followup"]["next_date"] if r["followup"] else since.isoformat(), r["proof_id"], r["tracked_id"]))
    return [ids for _, *ids in sorted(out, key=lambda x: x[0])][:AUTO_LIMIT]


def send_due(connect, to, now):
    """Send today's automatic reminders. Returns how many went out. A mail problem stops the run and is raised."""
    with connect() as conn:
        todo = due(conn, now)
    n = 0
    for ids in todo:
        try:
            with connect() as conn:
                m = write(conn, *ids, now)
            send(connect, *ids, m, to, AUTO, now)
            n += 1
        except ProofError as e:                  # answered or changed since the list was made
            print(f"  [REMIND] skipped one: {e}")
    return n
