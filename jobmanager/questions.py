"""
questions.py — a question on a job, for one person
==================================================
One row in job_questions per question. It is open until someone answers it, and the answer stays on the job.
Needs attention (attention.py) lists the open ones for everybody, and an answer for the person who asked until they
press Got it. Nobody signs in, so a question is for a name, and any person may answer it.

The table is made at every start, so it takes no database version number.
"""

NAME_MAX, TEXT_MAX = 40, 1000


class QuestionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS job_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER, asked_to TEXT NOT NULL, asked_by TEXT NOT NULL, body TEXT NOT NULL, asked_at TEXT NOT NULL,
        answer TEXT, answered_by TEXT, answered_at TEXT, seen_at TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_questions_job ON job_questions(job_id)")


def _name(v):
    return " ".join(v.split())[:NAME_MAX].strip()


def _text(v, what):
    """The whole text, or an error: cutting a question or an answer short could change what it says."""
    v = v.strip()
    if len(v) > TEXT_MAX:
        raise QuestionError(f"That {what} is too long. Keep it under {TEXT_MAX:,} characters.")
    return v


def same(a, b):
    return _name(a or "").casefold() == _name(b or "").casefold()


def of_job(conn, job_id):
    """Open ones first, oldest on top. Then the answered ones, newest on top."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM job_questions WHERE job_id=? ORDER BY id", (job_id,))]
    return [r for r in rows if not r["answered_at"]] + [r for r in reversed(rows) if r["answered_at"]]


def waiting(conn):
    """What Needs attention lists: open questions, and answers the person who asked has not marked as read. Any job
    counts, finished and archived ones too, so a question never drops out of sight."""
    return [dict(r) for r in conn.execute("""SELECT q.*, j.job_ticket, j.job_number, j.customer, j.due_date, j.folder_path
        FROM job_questions q JOIN jobs j ON j.id=q.job_id WHERE q.answered_at IS NULL OR q.seen_at IS NULL ORDER BY q.id""")]


def get(conn, qid):
    r = conn.execute("SELECT * FROM job_questions WHERE id=?", (qid,)).fetchone()
    if not r:
        raise QuestionError("That question was removed.", 404)
    return dict(r)


def ask(conn, job_id, to, body, who, ts, roll=None):
    to, who, body = _name(to), _name(who), _text(body, "question")
    if not body:
        raise QuestionError("Write the question first.")
    if not to:
        raise QuestionError("Pick who the question is for.")
    if not who:
        raise QuestionError("Enter your name, so they know who is asking.")
    if roll is not None and not conn.execute("SELECT 1 FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, roll)).fetchone():
        raise QuestionError("That roll is not on this job any more.")
    qid = conn.execute("INSERT INTO job_questions (job_id, roll_number, asked_to, asked_by, body, asked_at) VALUES (?,?,?,?,?,?)",
                       (job_id, roll, to, who, body, ts)).lastrowid
    return get(conn, qid)


def answer(conn, qid, text, who, ts):
    """Only the first answer counts. The second person is told, with what the first one said."""
    text, who = _text(text, "answer"), _name(who)
    if not text:
        raise QuestionError("Write the answer first.")
    if not who:
        raise QuestionError("Enter your name.")
    q = get(conn, qid)
    seen = ts if same(who, q["asked_by"]) else None          # nobody needs telling about their own answer
    if not conn.execute("UPDATE job_questions SET answer=?, answered_by=?, answered_at=?, seen_at=? WHERE id=? AND answered_at IS NULL",
                        (text, who, ts, seen, qid)).rowcount:
        q = get(conn, qid)
        raise QuestionError(f"{q['answered_by']} has already answered: {q['answer']}", 409)
    return get(conn, qid)


def seen(conn, qid, ts):
    conn.execute("UPDATE job_questions SET seen_at=? WHERE id=? AND answered_at IS NOT NULL AND seen_at IS NULL", (ts, qid))


def remove(conn, qid, answered):
    """answered: whether the person's screen showed an answer. One that came in since is not thrown away unread."""
    q = get(conn, qid)
    if q["answered_at"] and not answered:
        raise QuestionError(f"{q['answered_by']} has just answered: {q['answer']}", 409)
    conn.execute("DELETE FROM job_questions WHERE id=?", (qid,))
    return q
