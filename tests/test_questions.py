"""Asking one person a question about a job (jobmanager/questions.py), through the routes the page calls."""
import pytest


@pytest.fixture
def c(jm):
    return jm.app.app.test_client()


def new(jm, n=1):
    return jm.job(n)["job"]["id"]


def ask(c, jid, code=200, **more):
    r = c.post(f"/api/jobs/{jid}/questions", json={"to": "Sam", "body": "Is the gold ribbon right?", "who": "Dana", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def answer(c, qid, code=200, **more):
    r = c.post(f"/api/questions/{qid}/answer", json={"answer": "Yes, gold.", "who": "Sam", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def on_job(c, jid):
    return c.get(f"/api/jobs/{jid}").get_json()["questions"]


def lines(c):
    return [i for i in c.get("/api/attention").get_json()["items"] if i["kind"] == "question"]


def test_a_question_waits_in_needs_attention_until_it_is_answered(jm, c):
    jid = new(jm)
    ask(c, jid, roll_number=2)
    [q], [line] = on_job(c, jid), lines(c)
    assert (q["asked_to"], q["asked_by"], q["body"], q["roll_number"], q["answer"]) == ("Sam", "Dana", "Is the gold ribbon right?", 2, None)
    assert line["text"] == "Dana asks Sam: Is the gold ribbon right?" and line["action"] == {"type": "answer"}
    assert (line["job_id"], line["ticket"]) == (jid, "T1") and "roll 2" in line["detail"] and line["question"]["id"] == q["id"]
    answer(c, q["id"])
    [q], [line] = on_job(c, jid), lines(c)
    assert (q["answer"], q["answered_by"]) == ("Yes, gold.", "Sam")
    assert line["text"] == "Sam answered: Yes, gold." and line["action"] == {"type": "seen"} and line["question"]["asked_by"] == "Dana"
    assert c.post(f"/api/questions/{q['id']}/seen").status_code == 200
    assert lines(c) == [] and on_job(c, jid)[0]["answer"] == "Yes, gold."


def test_it_stays_in_sight_when_the_job_is_done_or_archived(jm, c):
    jid = new(jm)
    ask(c, jid)
    conn = jm.app.get_db()
    conn.execute("UPDATE jobs SET status='Complete', archived_at='2026-12-01 00:00:00'"); conn.commit(); conn.close()
    assert [i["job_id"] for i in lines(c)] == [jid]


def test_later_can_not_hide_a_question(jm, c):
    ask(c, new(jm))
    r = c.post("/api/attention/hide", json={"key": lines(c)[0]["key"], "mode": "3days", "who": "Sam"})
    assert r.status_code == 400 and len(lines(c)) == 1


def test_only_the_first_answer_counts(jm, c):
    jid = new(jm)
    ask(c, jid)
    qid = on_job(c, jid)[0]["id"]
    answer(c, qid)
    assert "Sam has already answered: Yes, gold." in answer(c, qid, 409, answer="No, silver.", who="Priya")["error"]
    assert on_job(c, jid)[0]["answer"] == "Yes, gold."


def test_answering_your_own_question_leaves_no_line(jm, c):
    jid = new(jm)
    ask(c, jid)
    answer(c, on_job(c, jid)[0]["id"], who=" dana ")
    assert lines(c) == []


def test_what_is_missing_is_said_and_nothing_is_saved(jm, c):
    jid = new(jm)
    for more, word in (({"to": " "}, "who"), ({"body": ""}, "question"), ({"who": ""}, "name"), ({"roll_number": 99}, "roll"),
                       ({"roll_number": "x"}, "roll"), ({"body": "x" * 1001}, "too long"), ({"to": ["Sam"]}, "who")):
        assert word in ask(c, jid, 400, **more)["error"], more
    assert ask(c, 999, 404)["error"] == "Job not found"
    assert on_job(c, jid) == []
    ask(c, jid)
    qid = on_job(c, jid)[0]["id"]
    for more in ({"answer": "  "}, {"who": ""}, {"answer": "x" * 1001}):
        answer(c, qid, 400, **more)
    assert on_job(c, jid)[0]["answered_at"] is None
    answer(c, 999, 404)


def test_open_questions_come_first(jm, c):
    jid = new(jm)
    for n in "1234":
        ask(c, jid, body=n)
    ids = [q["id"] for q in on_job(c, jid)]
    answer(c, ids[0]); answer(c, ids[2])
    assert [q["body"] for q in on_job(c, jid)] == ["2", "4", "3", "1"]


def test_removing_never_throws_away_an_answer_nobody_saw(jm, c):
    jid = new(jm)
    ask(c, jid)
    qid = on_job(c, jid)[0]["id"]
    answer(c, qid)
    assert c.delete(f"/api/questions/{qid}", json={"answered": False}).status_code == 409
    assert c.delete(f"/api/questions/{qid}", json={"answered": True}).status_code == 200
    assert on_job(c, jid) == [] and c.delete(f"/api/questions/{qid}", json={"answered": True}).status_code == 404


def test_the_activity_log_and_other_pcs_hear_about_it(jm, c):
    jid = new(jm)
    stamp = c.get("/api/stamp").get_json()["stamp"]
    ask(c, jid, roll_number=1)
    assert c.get("/api/stamp").get_json()["stamp"] != stamp
    answer(c, on_job(c, jid)[0]["id"])
    said = [(a["kind"], a["message"], a["actor"]) for a in c.get(f"/api/activity?job_id={jid}").get_json()["items"]][:2]
    assert said == [("note_answer", "Acme T1 roll 1: answer for Dana: Yes, gold.", "Sam"),
                    ("note_question", "Acme T1 roll 1: question for Sam: Is the gold ribbon right?", "Dana")]


def test_deleting_the_job_record_takes_its_questions_along(jm, c):
    jid = new(jm)
    ask(c, jid)
    conn = jm.app.get_db()
    conn.execute("DELETE FROM jobs WHERE id=?", (jid,)); conn.commit(); conn.close()
    assert lines(c) == []


def test_the_table_is_made_at_a_start_without_a_new_database_version(jm, c):
    conn = jm.app.get_db()
    conn.execute("DROP TABLE job_questions"); conn.commit(); conn.close()
    jm.app.init_db()
    ask(c, new(jm))
    jm.app.init_db()                             # and the next start keeps what is there
    assert len(lines(c)) == 1


def test_a_restore_counts_a_new_question_as_work_since_the_backup(jm, c):
    import os
    jid = new(jm)
    made = jm.app.make_backup()
    ask(c, jid)
    plan = jm.restore().plan_restore(os.path.join(jm.backups, made["file"]))
    assert [j["job_number"] for j in plan["changed_jobs"]] == ["JOB-0001"]
