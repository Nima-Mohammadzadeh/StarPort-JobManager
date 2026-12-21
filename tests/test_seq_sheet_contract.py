"""
What every sequential customer data sheet (CDO, Venture Research, Excelta, and any added later) must do.

These tests run once per sheet in generators.SEQ_SHEET_KEYS, so a new customer sheet is covered the
moment it is registered. The customer's own test file only has to prove the format is theirs (rows
copied from their real sheet). See .claude/skills/add-customer-data-sheet.
"""
import importlib
import os
import re
import sys
import threading

import pytest
from openpyxl import load_workbook

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sheets():
    """(key, customer) for every sequential sheet, read from the source tree at collection time."""
    sys.path.insert(0, SRC)
    try:
        g = importlib.import_module("generators")
        return [(k, g.DATA_SHEETS[k]["customer"]) for k in g.SEQ_SHEET_KEYS]
    finally:
        sys.path.remove(SRC)
        sys.modules.pop("generators", None)


# A sheet set up in Tools (custom_sheets.py), so the same rules hold for those. It is saved into each
# test's own app by the autouse fixture below; a fresh database gives it the key custom_1.
CUSTOM_KEY, CUSTOM_CUSTOMER = "custom_1", "Contract Custom Co"
CUSTOM_DEFN = {"customer": CUSTOM_CUSTOMER, "first_serial": 4_200,
               "columns": [{"header": "Prefix", "type": "text", "value": "AC0FFEE0"},
                           {"header": "Serial", "type": "serial", "digits": 16, "base": "dec"},
                           {"header": "EPC", "type": "combine", "template": "{Prefix}{Serial}"}],
               "epc_column": "EPC"}
SHEETS = _sheets() + [(CUSTOM_KEY, CUSTOM_CUSTOMER)]
ids = [k for k, _ in SHEETS]
each = pytest.mark.parametrize("sheet,customer", SHEETS, ids=ids)


@pytest.fixture(autouse=True)
def _custom_sheet(request):
    if "sheet" in request.fixturenames and request.getfixturevalue("sheet") == CUSTOM_KEY:
        jm = request.getfixturevalue("jm")
        saved = sys.modules["custom_sheets"].save(dict(CUSTOM_DEFN), who="test")
        assert saved["sheet_key"] == CUSTOM_KEY


# ── helpers ───────────────────────────────────────────────────────────────────
def gen():
    return sys.modules["generators"]


def fmt(sheet):
    return gen().SEQ_FORMATS[sheet]


def limits(jm, sheet):
    return jm.SHEETS.SEQ_SHEETS[sheet]


def make(jm, sheet, customer, n, qty=120, lpr=50, **kw):
    return jm.app.create_job({"customer": customer, "title": f"Tag {n}", "job_ticket": f"Q{n}",
                              "job_type": "special", "data_sheet": sheet, "quantity": qty, "lpr": lpr,
                              "overage_pct": 0, **kw})


def made(jm, sheet, customer, n, **kw):
    res, code = make(jm, sheet, customer, n, **kw)
    assert code == 201, res
    return res


def rolls_of(jm, job_id):
    c = jm.app.get_db()
    try:
        return [dict(r) for r in c.execute("SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job_id,))]
    finally:
        c.close()


def data_rows(res):
    """Every row of every Data sheet of a job, in file order, header excluded; plus the headers seen."""
    d = os.path.join(res["folder_path"], "Data")
    rows, headers = [], set()
    for f in sorted(os.listdir(d)):
        if f.endswith(".xlsx"):
            wb = load_workbook(os.path.join(d, f), read_only=True)
            try:
                got = list(wb.active.iter_rows(values_only=True))
            finally:
                wb.close()
            headers.add(tuple(got[0]))
            rows += [list(r) for r in got[1:]]
    return rows, headers


def fail_writes(jm, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(jm.encoding, "generate_seq_files", boom)
    monkeypatch.setattr(jm.encoding, "generate_cdo_files", boom)


def lookup(jm, raw, job_id=""):
    return jm.app.app.test_client().post("/api/rewind/lookup", json={"raw": raw, "job_id": job_id}).get_json()


# ── the EPC format ────────────────────────────────────────────────────────────
@each
def test_epc_is_fixed_width_upper_hex_and_sorts_like_the_serial(jm, sheet, customer):
    """The roll lookup compares epc_start <= tag <= epc_end as text, so text order must be serial order."""
    epc, lim = fmt(sheet)["epc"], limits(jm, sheet)
    first, top = lim["first"], lim["max"]
    ns = sorted({first, first + 1, first + 9, first + 10, first + 99, first + 100,
                 (first + top) // 2, top - 1, top})
    epcs = [epc(n) for n in ns]
    assert {len(e) for e in epcs} in ({8}, {24}), epcs
    assert all(re.fullmatch(r"[0-9A-F]+", e) for e in epcs), epcs
    assert epcs == sorted(epcs)


@each
def test_serial_reads_back_out_of_the_epc(jm, sheet, customer):
    """The scan lookup's label number and FIRST/LAST call-out come from this. At small serials the
    'last 8 digits' fallback can give the right answer by chance, so the largest serial is checked too."""
    epc, lim = fmt(sheet)["epc"], limits(jm, sheet)
    for n in (lim["first"], lim["first"] + 12_345, lim["max"]):
        assert jm.app.seq_serial(sheet, epc(n)) == n


@each
def test_every_row_is_built_from_its_serial(jm, sheet, customer):
    f = fmt(sheet)
    n = limits(jm, sheet)["first"]
    row = f["row"](n)
    assert len(row) == len(f["header"])
    assert f["epc"](n) in [str(c) for c in row]                 # the EPC the rolls use is on the sheet


# ── a new job ─────────────────────────────────────────────────────────────────
@each
def test_job_data_sheet_and_rolls_agree(jm, sheet, customer):
    start = jm.SHEETS.next_start(sheet)
    assert start == limits(jm, sheet)["first"]
    res = made(jm, sheet, customer, 1, qty=120, lpr=50)
    assert res["job"]["start_serial"] == start
    rows, headers = data_rows(res)
    assert headers == {tuple(fmt(sheet)["header"])}
    assert rows == [fmt(sheet)["row"](n) for n in range(start, start + 120)]
    rl = rolls_of(jm, res["job"]["id"])
    assert [(r["serial_start"], r["serial_end"]) for r in rl] == [(start, start + 49), (start + 50, start + 99),
                                                                  (start + 100, start + 119)]
    epc = fmt(sheet)["epc"]
    assert all(r["epc_start"] == epc(r["serial_start"]) and r["epc_end"] == epc(r["serial_end"]) for r in rl)


@each
def test_next_job_continues_and_never_repeats(jm, sheet, customer):
    a = made(jm, sheet, customer, 2, qty=100)
    b = made(jm, sheet, customer, 3, qty=30)
    assert b["job"]["start_serial"] == a["job"]["start_serial"] + 100
    ra, _ = data_rows(a)
    rb, _ = data_rows(b)
    assert not {tuple(r) for r in ra} & {tuple(r) for r in rb}


@each
def test_concurrent_jobs_get_distinct_numbers(jm, sheet, customer):
    out = []
    ts = [threading.Thread(target=lambda i=i: out.append(make(jm, sheet, customer, 10 + i, qty=40))) for i in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert all(code == 201 for _, code in out), out
    starts = sorted(res["job"]["start_serial"] for res, _ in out)
    first = limits(jm, sheet)["first"]
    assert starts == [first, first + 40, first + 80, first + 120]


@each
def test_failed_job_leaves_a_gap_never_a_repeat(jm, sheet, customer, monkeypatch):
    start = jm.SHEETS.next_start(sheet)
    fail_writes(jm, monkeypatch)
    res, code = make(jm, sheet, customer, 4, qty=70)
    assert code == 500, res
    monkeypatch.undo()
    ok = made(jm, sheet, customer, 5, qty=10)
    assert ok["job"]["start_serial"] == start + 70             # the 70 burned numbers are skipped, not reused
    c = jm.app.get_db()
    owners = [r[0] for r in c.execute("SELECT job_number FROM sheet_serials WHERE sheet=? ORDER BY id", (sheet,))]
    c.close()
    assert len(owners) == 2 and len(set(owners)) == 2          # the failed job's number is not reused


@each
def test_series_survives_losing_the_database_and_the_log(jm, sheet, customer):
    res = made(jm, sheet, customer, 6, qty=25)
    end = res["job"]["start_serial"] + 24
    c = jm.app.get_db(); c.execute("DELETE FROM sheet_serials"); c.commit(); c.close()
    assert jm.SHEETS.next_start(sheet) == end + 1
    os.remove(jm.SHEETS._log_path(sheet))
    assert jm.SHEETS.next_start(sheet) == end + 1              # the journal remembers


@each
def test_stops_at_the_largest_serial(jm, sheet, customer):
    lim = limits(jm, sheet)
    jm.SHEETS.reserve(sheet, "FILL", lim["max"] - 5 - lim["first"] + 1)    # 5 numbers left
    res, code = make(jm, sheet, customer, 7, qty=10)
    assert code == 400 and f"{lim['max']:,}" in res["error"], res


@each
def test_only_its_own_customer_can_use_it(jm, sheet, customer):
    res, code = make(jm, sheet, customer + " Other", 8)
    assert code == 400, res
    _, code = make(jm, sheet, customer.upper(), 9)             # any capitalization is the same customer
    assert code == 201


@each
def test_meta_lists_it_with_its_next_number(jm, sheet, customer):
    m = jm.app.app.test_client().get("/api/meta").get_json()
    assert sheet in {d["key"] for d in m["data_sheets"]}
    assert m["seq_next"][sheet] == limits(jm, sheet)["first"]


# ── add data to a job ─────────────────────────────────────────────────────────
@each
def test_addition_continues_the_series_with_matching_rolls_and_rows(jm, sheet, customer):
    a = made(jm, sheet, customer, 20, qty=100, lpr=50)
    out, code = jm.app.add_data(a["job"]["id"], {"quantity": 60, "reason": "short run", "added_by": "Sam"})
    assert code == 201, out
    ad = out["addition"]
    assert (ad["serial_start"], ad["serial_end"]) == (a["job"]["start_serial"] + 100, a["job"]["start_serial"] + 159)
    rows, headers = data_rows(a)
    assert headers == {tuple(fmt(sheet)["header"])}
    want = [fmt(sheet)["row"](n) for n in range(a["job"]["start_serial"], ad["serial_end"] + 1)]
    assert sorted(rows, key=repr) == sorted(want, key=repr)   # the addition writes its own file(s)
    epc = fmt(sheet)["epc"]
    new = [r for r in rolls_of(jm, a["job"]["id"]) if r["addition_id"] == ad["id"]]
    assert new and new[0]["serial_start"] == ad["serial_start"] and new[-1]["serial_end"] == ad["serial_end"]
    assert all(r["epc_start"] == epc(r["serial_start"]) and r["epc_end"] == epc(r["serial_end"]) for r in new)
    b = made(jm, sheet, customer, 21, qty=10)
    assert b["job"]["start_serial"] == ad["serial_end"] + 1


@each
def test_failed_addition_leaves_a_gap_never_a_repeat(jm, sheet, customer, monkeypatch):
    a = made(jm, sheet, customer, 22, qty=50)
    fail_writes(jm, monkeypatch)
    out, code = jm.app.add_data(a["job"]["id"], {"quantity": 30, "reason": "short run", "added_by": "Sam"})
    assert code == 500, out
    monkeypatch.undo()
    b = made(jm, sheet, customer, 23, qty=10)
    assert b["job"]["start_serial"] == a["job"]["start_serial"] + 80


# ── scanning a tag (rewind and floor pages) ───────────────────────────────────
@each
def test_scanned_tag_finds_its_roll_and_label(jm, sheet, customer):
    res = made(jm, sheet, customer, 30, qty=120, lpr=50)
    jid = res["job"]["id"]
    r2 = rolls_of(jm, jid)[1]
    got = lookup(jm, r2["epc_start"])
    assert got["result"] == "found", got
    assert got["roll"]["roll_number"] == 2 and got["roll"]["label_no"] == 1 and got["roll"]["position"] == "first"
    got = lookup(jm, r2["epc_end"], jid)
    assert got["result"] == "found" and got["roll"]["label_no"] == 50 and got["roll"]["position"] == "last", got
    mid = fmt(sheet)["epc"](r2["serial_start"] + 9)
    got = lookup(jm, mid.lower(), jid)                        # scanners may send lower case
    assert got["result"] == "found" and got["roll"]["label_no"] == 10, got


@each
def test_tag_never_issued_is_not_found(jm, sheet, customer):
    made(jm, sheet, customer, 31, qty=20)
    got = lookup(jm, fmt(sheet)["epc"](limits(jm, sheet)["max"]))
    assert got["result"] != "found", got
