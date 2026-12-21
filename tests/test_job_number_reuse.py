"""A job number is never handed out again once any serial or sheet number was recorded under it.

The sheet log, sheet_serials, the UPC registry and the journals name the job number a range was
taken for. If a failed job gave its number back, the next job would get it, and two jobs would
share one number in those records."""
import pytest

CDO = {"customer": "CDO", "title": "CDO tags", "job_type": "special", "data_sheet": "cdo_seq",
       "quantity": 100, "lpr": 50}


def boom(*a, **k):
    raise RuntimeError("disk full")


def cdo(jm, ticket):
    return jm.app.create_job({**CDO, "job_ticket": ticket})


def upc_job(jm, ticket, n=1):
    return jm.app.create_job({"customer": "Acme", "title": f"Shirt {ticket}", "job_ticket": ticket,
                              "upc": jm.upc(n), "quantity": 100, "lpr": 50})


def sheet_rows(jm):
    with jm.db.connect() as c:
        return [(r[0], r[1]) for r in c.execute("SELECT job_number, note FROM sheet_serials ORDER BY id")]


def job_numbers(jm):
    with jm.db.connect() as c:
        return [r[0] for r in c.execute("SELECT job_number FROM jobs ORDER BY id")]


def test_failed_sheet_job_does_not_give_its_number_to_the_next_job(jm, monkeypatch):
    monkeypatch.setattr(jm.encoding, "generate_cdo_files", boom)
    res, code = cdo(jm, "F1")
    assert code == 500, res
    monkeypatch.undo()
    ok, code = cdo(jm, "F2")
    assert code == 201, ok
    rows = sheet_rows(jm)
    assert rows[0][0] == "JOB-0001" and rows[0][1].startswith("VOID")
    assert ok["job_number"] == "JOB-0002"
    assert [r[0] for r in rows] == ["JOB-0001", "JOB-0002"]        # one job number per range, never shared
    assert job_numbers(jm) == ["JOB-0002"]                          # the failed job itself is gone


def test_crash_after_sheet_numbers_keeps_the_number_used(jm, monkeypatch):
    monkeypatch.setattr(jm.encoding, "roll_plan_seq", boom)
    with pytest.raises(RuntimeError):
        cdo(jm, "F3")
    monkeypatch.undo()
    ok, code = cdo(jm, "F4")
    assert code == 201 and ok["job_number"] == "JOB-0002", ok


def test_upc_reservation_that_fails_after_writing_keeps_the_number_used(jm, monkeypatch):
    """The registry line is written, then the database step fails (e.g. locked): the range names JOB-0001."""
    real = jm.SS.reserve

    def half(*a, **k):
        real(*a, **k)
        raise RuntimeError("database is locked")
    monkeypatch.setattr(jm.SS, "reserve", half)
    res, code = upc_job(jm, "U1")
    assert code == 500, res
    monkeypatch.undo()
    ok, code = upc_job(jm, "U2")
    assert code == 201 and ok["job_number"] == "JOB-0002", ok
    owners = [r["job_number"] for r in jm.R.read_records(jm.upc(1))]
    assert owners == ["JOB-0001", "JOB-0002"]


def test_failure_before_any_numbers_still_gives_the_number_back(jm, monkeypatch):
    """Nothing was recorded under the number, so it is safe (and tidier) to reuse it."""
    monkeypatch.setattr(jm.app.os, "makedirs", boom)
    res, code = cdo(jm, "F5")
    assert code == 500, res
    monkeypatch.undo()
    ok, code = cdo(jm, "F6")
    assert code == 201 and ok["job_number"] == "JOB-0001", ok
    assert sheet_rows(jm) == [("JOB-0001", "base")]


def test_refused_before_any_numbers_still_gives_the_number_back(jm):
    jm.SHEETS.reserve("cdo_seq", "FILL", jm.SHEETS.SEQ_SHEETS["cdo_seq"]["max"]
                      - jm.SHEETS.SEQ_SHEETS["cdo_seq"]["first"] - 9)       # 10 numbers left
    res, code = cdo(jm, "F7")                                              # wants 100: refused
    assert code == 400, res
    ok, code = jm.app.create_job({**CDO, "job_ticket": "F8", "quantity": 5})
    assert code == 201 and ok["job_number"] == "JOB-0001", ok
