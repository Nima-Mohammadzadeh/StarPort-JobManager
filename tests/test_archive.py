"""Archive page: paging and sorting, filter choices, CSV export, bulk Move back, and auto-archive of
cancelled jobs."""
import csv
import io


def client(jm):
    return jm.app.app.test_client()


def sql(jm, query, args=()):
    conn = jm.app.get_db()
    try:
        rows = conn.execute(query, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def archived_job(jm, n, ticket, customer="Acme", when="2026-11-01 10:00:00"):
    jid = jm.job(n, ticket=ticket)["job"]["id"]
    sql(jm, "UPDATE jobs SET status='Complete', customer=?, archived_at=? WHERE id=?", (customer, when, jid))
    return jid


def test_archive_pages_sort_by_ticket_with_roll_counts(jm):
    ids = {t: archived_job(jm, i, str(t)) for i, t in enumerate([40007, 40100, 40020, 40003, 40055])}
    sql(jm, "UPDATE job_rolls SET status='verified' WHERE job_id=? AND roll_number=1", (ids[40100],))
    c = client(jm)
    d = c.get("/api/archive?sort=ticket&dir=desc&size=10&page=1").get_json()
    assert [j["job_ticket"] for j in d["jobs"]] == ["40100", "40055", "40020", "40007", "40003"]
    top = d["jobs"][0]
    assert top["roll_total"] == 3 and top["roll_done"] == 1
    # page 2 of size 10 with 5 rows is clamped to page 1
    d2 = c.get("/api/archive?sort=ticket&dir=asc&size=10&page=2").get_json()
    assert d2["page"] == 1 and [j["job_ticket"] for j in d2["jobs"]][:2] == ["40003", "40007"]


def test_archive_paging_keeps_order_across_pages(jm):
    for i in range(25):
        archived_job(jm, i, str(41000 + i), when=f"2026-11-{1 + i:02d} 10:00:00")
    c = client(jm)
    seen = []
    for page in (1, 2, 3):
        d = c.get(f"/api/archive?size=10&page={page}").get_json()
        assert d["total"] == 25 and d["pages"] == 3
        seen += [j["job_ticket"] for j in d["jobs"]]
    assert seen == [str(41000 + i) for i in reversed(range(25))]


def test_archive_filter_choices_only_when_asked(jm):
    archived_job(jm, 1, "40001", customer="Zed Co")
    archived_job(jm, 2, "40002", customer="acme")
    c = client(jm)
    plain = c.get("/api/archive").get_json()
    assert "customers" not in plain and "statuses" not in plain
    meta = c.get("/api/archive?meta=1").get_json()
    assert meta["customers"] == ["acme", "Zed Co"] and meta["statuses"] == ["Complete"]


def test_archive_export_csv_follows_filters(jm):
    archived_job(jm, 1, "40001", customer="Acme")
    archived_job(jm, 2, "40002", customer="Other")
    jm.job(3, ticket="40003")                                   # not archived: never exported
    sql(jm, "UPDATE jobs SET title='=HYPERLINK(\"x\")' WHERE job_ticket='40001'")
    r = client(jm).get("/api/archive/export.csv?customer=Acme&page=9&size=10")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    assert "attachment" in r.headers["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(r.get_data(as_text=True).lstrip("\ufeff"))))
    assert rows[0][:4] == ["Ticket", "Job number", "Customer", "Item"]
    assert len(rows) == 2 and rows[1][0] == "40001"
    assert rows[1][3].startswith("'=")                         # Excel reads it as text, not a formula
    everything = client(jm).get("/api/archive/export.csv").get_data(as_text=True)
    assert "40002" in everything and "40003" not in everything


def test_bulk_move_back(jm):
    a = archived_job(jm, 1, "40001")
    b = archived_job(jm, 2, "40002")
    live = jm.job(3, ticket="40003")["job"]["id"]
    r = client(jm).post("/api/archive/restore", json={"ids": [a, b, live, 99999, a]},
                        headers={"X-Operator": "Brett"})
    assert r.status_code == 200 and r.get_json()["moved"] == 2
    rows = dict(sql(jm, "SELECT id, archived_at FROM jobs"))
    assert rows[a] is None and rows[b] is None
    done = sql(jm, "SELECT completed_at FROM jobs WHERE id=?", (a,))[0][0]
    assert done is not None                                    # auto-archive waits again from now
    log = sql(jm, "SELECT actor, message FROM activity WHERE kind='archived' ORDER BY id")
    assert [m for _, m in log][-2:] == ["Acme 40001 moved back to jobs", "Acme 40002 moved back to jobs"]
    assert {who for who, _ in log} == {"Brett"}
    assert client(jm).get("/api/archive").get_json()["total"] == 0


def test_bulk_move_back_refuses_bad_input(jm):
    c = client(jm)
    for body in ({}, {"ids": []}, {"ids": "1,2"}, {"ids": ["1"]}, {"ids": [True]}, {"ids": [0]}, {"ids": [2**63]}, {"ids": list(range(1, 502))}, [1]):
        assert c.post("/api/archive/restore", json=body).status_code == 400


# ── auto-archive of cancelled jobs ──────────────────────────────────────────────
def cancelled_job(jm, n, hours_ago=48):
    jid = jm.job(n, ticket=str(42000 + n))["job"]["id"]
    assert client(jm).patch(f"/api/jobs/{jid}", json={"status": "Cancelled"}).status_code == 200
    sql(jm, "UPDATE jobs SET updated_at=datetime('now','localtime',?) WHERE id=?", (f"-{hours_ago} hours", jid))
    return jid


def archived_at(jm, jid):
    return sql(jm, "SELECT archived_at FROM jobs WHERE id=?", (jid,))[0][0]


def test_cancelled_jobs_auto_archive_by_default(jm):
    assert client(jm).post("/api/settings", json={"auto_archive_hours": 24}).status_code == 200
    old, recent = cancelled_job(jm, 1), cancelled_job(jm, 2, hours_ago=2)
    pending = jm.job(3, ticket="42003")["job"]["id"]
    sql(jm, "UPDATE jobs SET updated_at=datetime('now','localtime','-72 hours') WHERE id=?", (pending,))
    assert jm.app.auto_archive_completed() == 1
    assert archived_at(jm, old) and not archived_at(jm, recent) and not archived_at(jm, pending)
    msg = sql(jm, "SELECT message FROM activity WHERE job_id=? AND kind='archived'", (old,))[0][0]
    assert "24 h after it was cancelled" in msg


def test_cancelled_auto_archive_can_be_turned_off(jm):
    c = client(jm)
    r = c.post("/api/settings", json={"auto_archive_hours": 24, "auto_archive_cancelled": False})
    assert r.get_json()["settings"]["auto_archive_cancelled"] is False
    jid = cancelled_job(jm, 1)
    assert jm.app.auto_archive_completed() == 0 and not archived_at(jm, jid)
    assert c.post("/api/settings", json={"auto_archive_cancelled": True}).get_json()["settings"]["auto_archive_cancelled"]
    assert jm.app.auto_archive_completed() == 1


def test_cancelled_job_with_running_roll_stays(jm):
    client(jm).post("/api/settings", json={"auto_archive_hours": 24})
    jid = cancelled_job(jm, 1)
    sql(jm, "UPDATE job_rolls SET status='running' WHERE job_id=? AND roll_number=1", (jid,))
    assert jm.app.auto_archive_completed() == 0 and not archived_at(jm, jid)


def test_auto_archive_off_leaves_cancelled_jobs(jm):
    client(jm).post("/api/settings", json={"auto_archive_hours": 0})
    jid = cancelled_job(jm, 1)
    assert jm.app.auto_archive_completed() == 0 and not archived_at(jm, jid)
