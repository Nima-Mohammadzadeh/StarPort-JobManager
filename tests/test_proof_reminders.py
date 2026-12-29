"""The reminder email: what it says, who gets one, and moving the follow-up on once it was sent."""
from datetime import date, timedelta

import pytest

from test_proof_followups import ago, api, follow, proof  # noqa: F401  (api is a fixture)


def write(api, **ids):
    r = api.get("/api/proofs/reminder", query_string=ids)
    return r.get_json() if r.status_code == 200 else r.status_code


def mark(api, m, **change):
    keys = ("proof_id", "tracked_id", "kind", "version_id", "rev", "next_date")
    return api.post("/api/proofs/reminder", json={**{k: m[k] for k in keys}, **change})


def test_the_email_says_which_proof_and_how_long_it_waited(jm, api):
    pid, vid = proof(jm, "036000200034", ago(9), state="awaiting")
    with jm.db.connect() as conn:
        conn.execute("UPDATE proofs SET description='Shelf talker'"); conn.commit()
    m = write(api, proof_id=pid)
    assert (m["kind"], m["version_id"], m["rev"], m["last"], m["to"]) == ("approval", vid, 0, None, "")
    assert m["subject"] == f"Reminder: please approve the proof for Shelf talker (PF-{pid:04})"
    since = date.today() - timedelta(days=9)
    assert f"waiting for 9 days, since {since:%B} {since.day}, {since.year}." in m["body"]
    assert f"Shelf talker\nItem: 036000200034\nLabel size: 2.00 x 1.00\nProof number: PF-{pid:04}\n\n" in m["body"]
    assert api.get(f"/api/proofs/{pid}").get_json()["followup"] is None          # writing it saves nothing


def test_one_made_today_has_not_waited(jm, api):
    pid, _ = proof(jm, "new", ago(0), state="awaiting")
    assert "waiting for your approval" in write(api, proof_id=pid)["body"] and "days" not in write(api, proof_id=pid)["body"]


def test_a_newer_version_waiting_is_the_one_asked_about(jm, api):
    pid, _ = proof(jm, "two", ago(900))
    with jm.db.connect() as conn:
        v2 = conn.execute("INSERT INTO proof_versions (proof_id, n, pf_number, state, source, created_at) VALUES (?,2,'PF-NEW','awaiting','upload',?)",
                          (pid, ago(2))).lastrowid
        conn.commit()
    m = write(api, proof_id=pid)
    assert (m["kind"], m["version_id"]) == ("approval", v2)
    assert "Proof number: PF-NEW\nVersion: 2" in m["body"]


def test_each_reason_asks_for_the_right_thing(jm, api):
    old, _ = proof(jm, "old", ago(900)); soon, _ = proof(jm, "soon", ago(700), ago(690)); bare, _ = proof(jm, "bare", ago(100))
    api.post("/api/proofs/tracked", json={"customer": "Nova", "item": "A-1"})
    for ids, kind, says in ((dict(proof_id=old), "renewal", "ran out on"), (dict(proof_id=soon), "renewal", "runs out on"),
                            (dict(proof_id=bare), "confirm", "the date you approved it"), (dict(tracked_id=1), "artwork", "send us the artwork")):
        m = write(api, **ids)
        assert m["kind"] == kind and says in m["body"]
    assert mark(api, m).status_code == 200
    r = api.get("/api/proofs/followups?scope=tracked").get_json()["rows"][0]
    assert (r["followup"]["status"], r["followup"]["owner"]) == ("Proof requested", "Dana")


def test_nothing_to_ask_the_customer_means_no_reminder(jm, api):
    good, _ = proof(jm, "good", ago(100), ago(90)); mine, _ = proof(jm, "mine", ago(5), state="draft")
    odd, _ = proof(jm, "odd", ago(100), ago(200))                                # approved before its artwork: ours to fix
    assert [write(api, proof_id=p) for p in (good, mine, odd)] == [409] * 3
    assert write(api, proof_id=999) == 404 and write(api) == 404
    assert {r["item"]: r["remind"] for r in api.get("/api/proofs/followups?scope=all").get_json()["rows"]} == {"good": None, "mine": None, "odd": None}


def test_marking_it_sent_moves_the_follow_up_and_is_logged(jm, api):
    pid, _ = proof(jm, "wait", ago(9), state="awaiting")
    follow(api, proof_id=pid, owner="Sam", next_date=ago(0), note="Kim is away")
    m = write(api, proof_id=pid)
    assert m["rev"] == 1 and mark(api, m).status_code == 200
    d = api.get(f"/api/proofs/{pid}").get_json()
    f = d["followup"]
    assert (f["status"], f["owner"], f["note"], f["next_date"], f["rev"]) == ("Awaiting approval", "Sam", "Kim is away", m["next_date"], 2)
    assert d["log"][0]["detail"] == f"Reminder sent: Awaiting approval, Sam, next {m['next_date']}"
    assert api.get("/api/proofs/todo").get_json()["followups"] == 0
    assert write(api, proof_id=pid)["last"]["actor"] == "Dana"
    assert "Reminder sent" in api.get("/api/proofs/reports/history").get_data(as_text=True)
    assert mark(api, m).status_code == 409                                       # pressed again on another PC


def test_a_reminder_for_something_that_changed_is_not_recorded(jm, api):
    pid, vid = proof(jm, "wait", ago(9), state="awaiting")
    m = write(api, proof_id=pid)
    assert mark(api, m, next_date=ago(0)).status_code == 400 and mark(api, m, next_date=None).status_code == 400
    assert mark(api, m, version_id=vid + 1).status_code == 409
    ok = api.post(f"/api/proofs/versions/{vid}/approve", json={"on": ago(0), "by": "Kim", "reference": "Email"})
    assert ok.status_code == 200 and mark(api, m).status_code == 409             # the customer answered meanwhile
    assert api.get(f"/api/proofs/{pid}").get_json()["followup"] is None


def test_the_next_date_is_never_a_weekend(jm):
    from jobmanager.proofs import proof_reminders as R
    monday = date(2026, 12, 28)
    assert [(R.ask_again(monday + timedelta(days=i)) - monday).days for i in range(7)] == [3, 4, 7, 7, 7, 8, 9]


def test_the_usual_addresses_come_from_settings(jm, api):
    save = lambda to: api.post("/api/settings", json={"reminder_to": to})
    assert save(" sam@example.com, kim@example.com\nsam@example.com").get_json()["settings"]["reminder_to"] == "sam@example.com; kim@example.com"
    pid, _ = proof(jm, "wait", ago(9), state="awaiting")
    assert write(api, proof_id=pid)["to"] == "sam@example.com; kim@example.com"
    for bad in ("sam", "sam@x", "sam@x..com", "@x.com", "a@b@c.com", "a@" + "!." * 5000, "a@b.com?bcc=c@d.com", 5):
        assert save(bad).status_code == 400
    api.post("/api/settings", json={"auto_archive_hours": 10})                   # another screen's save leaves it alone
    assert write(api, proof_id=pid)["to"] and save("").get_json()["settings"]["reminder_to"] == ""


class FakeSMTP:
    """The mail server: keeps what it was asked to send."""
    sent, fail = [], None

    def __init__(self, host, port, timeout=None):
        self.where = (host, port)

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, context=None): self.tls = context.check_hostname

    def login(self, user, password):
        assert self.tls and self.where == ("smtp.gmail.com", 587) and (user, password) == ("jm@example.com", "abcd%efgh")
        if self.fail:
            raise self.fail

    def send_message(self, m):
        self.sent.append(m)
        return {}


@pytest.fixture
def mail(jm, api, monkeypatch):
    from jobmanager import mailer
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(FakeSMTP, "sent", []); monkeypatch.setattr(FakeSMTP, "fail", None)
    with open(jm.config.CONFIG_INI, "a") as f:
        f.write("\n[email]\naddress = jm@example.com\npassword = abcd %efgh\n")
    api.post("/api/settings", json={"reminder_to": "sam@example.com; kim@example.com", "reminder_auto": True})
    return FakeSMTP


def test_send_now_emails_the_usual_addresses_and_moves_the_follow_up(jm, api, mail, tmp_path):
    pdf = tmp_path / "Acme - PF.pdf"; pdf.write_bytes(b"%PDF-1.4 art")
    pid, _ = proof(jm, "wait", ago(9), state="awaiting", path=str(pdf))
    m = write(api, proof_id=pid)
    assert m["from"] == "jm@example.com"
    assert mark(api, m, send=True, subject="Edited", body="Hi Kim", to=m["to"]).status_code == 200
    e = mail.sent[0]
    assert (e["To"], e["Subject"], e["From"]) == ("sam@example.com, kim@example.com", "Edited", "jm@example.com")
    assert e.get_body().get_content().strip() == "Hi Kim"
    assert [(a.get_filename(), a.get_content()) for a in e.iter_attachments()] == [("Acme - PF.pdf", b"%PDF-1.4 art")]
    assert api.get(f"/api/proofs/{pid}").get_json()["followup"]["next_date"] == m["next_date"]
    assert mark(api, m, send=True, subject="Edited", body="Hi Kim").status_code == 409 and len(mail.sent) == 1      # pressed twice


def test_an_email_that_did_not_go_out_moves_nothing(jm, api, mail):
    import smtplib
    pid, _ = proof(jm, "wait", ago(9), state="awaiting")
    m = write(api, proof_id=pid)
    say = lambda **c: mark(api, m, send=True, **{"subject": "S", "body": "B", **c})
    assert "only sends to" in say(to="boss@elsewhere.com").get_json()["error"]
    assert say(subject="a\nBcc: x@y.com").status_code == 400 and say(body="").status_code == 400
    mail.fail = smtplib.SMTPAuthenticationError(535, b"no")
    assert "app password" in say().get_json()["error"]
    mail.fail = OSError("down")
    assert "could not be reached" in say().get_json()["error"]
    assert not mail.sent and api.get(f"/api/proofs/{pid}").get_json()["followup"] is None


def test_without_an_account_nothing_is_sent(jm, api):
    api.post("/api/settings", json={"reminder_to": "sam@example.com", "reminder_auto": True})
    proof(jm, "wait", ago(9), state="awaiting")
    assert api.get("/api/email").get_json()["from"] == "" and jm.app.send_reminders(WORKDAY) == 0
    assert "No email account" in api.post("/api/email/test").get_json()["error"]


from datetime import datetime  # noqa: E402

_d = date.today()
WORKDAY = datetime.combine(_d + timedelta(days=(7 - _d.weekday()) % 7 if _d.weekday() > 4 else 0), datetime.min.time()).replace(hour=9)


def test_automatic_reminders_chase_only_what_is_due_once_a_day(jm, api, mail):
    slow, _ = proof(jm, "slow", ago(9), state="awaiting"); proof(jm, "fresh", ago(1), state="awaiting"); proof(jm, "old", ago(900))
    due, _ = proof(jm, "due", ago(900)); later, _ = proof(jm, "later", ago(9), state="awaiting"); shut, _ = proof(jm, "good", ago(100), ago(90))
    follow(api, proof_id=due, next_date=ago(0)); follow(api, proof_id=later, next_date=ago(-20)); follow(api, proof_id=shut, next_date=ago(0))
    assert jm.app.send_reminders(WORKDAY.replace(hour=7)) == 0
    saturday = WORKDAY + timedelta(days=5 - WORKDAY.weekday())
    assert jm.app.send_reminders(saturday) == 0 and not mail.sent
    assert jm.app.send_reminders(WORKDAY) == 2
    assert sorted(e["Subject"].split(" for ")[1].split()[0] for e in mail.sent) == ["due", "slow"]
    f = api.get(f"/api/proofs/{slow}").get_json()["followup"]
    assert f["owner"] is None and f["updated_by"] == "Job Manager" and f["next_date"] > f"{WORKDAY:%Y-%m-%d}"
    assert jm.app.send_reminders(WORKDAY) == 0 and len(mail.sent) == 2
    api.post("/api/settings", json={"reminder_auto": False})
    assert jm.app.send_reminders(WORKDAY + timedelta(days=7)) == 0


def test_a_failed_morning_is_tried_again_and_a_backlog_is_capped(jm, api, mail, monkeypatch):
    from jobmanager import mailer
    monkeypatch.setattr(jm.app.REMIND, "AUTO_LIMIT", 2)
    for i in range(3):
        proof(jm, f"w{i}", ago(9 + i), state="awaiting")
    mail.fail = OSError("down")
    with pytest.raises(mailer.MailError):
        jm.app.send_reminders(WORKDAY)
    mail.fail = None
    assert jm.app.send_reminders(WORKDAY) == 2
    assert "w2" in mail.sent[0]["Subject"]                                       # the longest wait first


def test_the_test_email_and_the_password_stays_private(jm, api, mail):
    assert api.post("/api/email/test").get_json()["to"] == "sam@example.com; kim@example.com"
    assert mail.sent[0]["Subject"] == "Test email from Job Manager"
    assert "efgh" not in api.get("/api/email").get_data(as_text=True) + str(api.get("/api/settings").get_data(as_text=True))
