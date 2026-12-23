"""Jobs list: the roll totals the Rolls column draws."""
from test_archive import client, sql


def test_jobs_list_has_labels_and_open_roll_numbers(jm):
    jid = jm.job(1, qty=100)["job"]["id"]
    rolls = sql(jm, "SELECT roll_number, quantity FROM job_rolls WHERE job_id=? ORDER BY roll_number", (jid,))
    assert len(rolls) >= 3, "the job needs at least three rolls for this test"
    for number, status in ((1, "verified"), (2, "running"), (3, "paused")):
        sql(jm, "UPDATE job_rolls SET status=? WHERE job_id=? AND roll_number=?", (status, jid, number))
    j = client(jm).get("/api/jobs").get_json()["jobs"][0]
    qty = {r[0]: r[1] for r in rolls}
    assert j["roll_qty"] == sum(qty.values())
    assert j["roll_done_qty"] == qty[1]
    assert (j["roll_running_nos"], j["roll_running_qty"]) == ("2", qty[2])
    assert (j["roll_paused_nos"], j["roll_paused_qty"]) == ("3", qty[3])
