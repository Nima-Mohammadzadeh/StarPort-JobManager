"""A registry line typed by hand, from an older format or cut short still uses up its serials: nothing may be given out inside it."""
import os

import pytest

B = 26_000_000_000
TS = "2025-01-01 00:00:00"

# (what is odd, the line, first and last serial it uses up)
ODD = {
    "no quantity": (f"{TS} | OLD-1 | {B + 1} | {B + 1000}", B + 1, B + 1000),
    "blank quantity": (f"{TS} | OLD-1 | {B + 1} | {B + 1000} |  | base", B + 1, B + 1000),
    "quantity in words": (f"{TS} | OLD-1 | {B + 1} | {B + 1000} | about 1000 | base", B + 1, B + 1000),
    "commas": (f"{TS} | OLD-1 | {B + 1:,} | {B + 1000:,} | 1,000 | base", B + 1, B + 1000),
    "start in words": (f"{TS} | OLD-1 | unknown | {B + 1000} | 1000 | base", 1, B + 1000),
    "end missing, quantity there": (f"{TS} | OLD-1 | {B + 1} |  | 1000 | base", B + 1, B + 1000),
    "start and end swapped": (f"{TS} | OLD-1 | {B + 1000} | {B + 1} | 1000 | base", B + 1, B + 1000),
}
CASES = pytest.mark.parametrize("text, first, last", ODD.values(), ids=ODD)


def put(jm, upc, *lines):
    path = os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"# UPC Serial Registry: {upc}\n#\n" + "".join(ln + "\n" for ln in lines))
    return path


def manual(jm, n, start, qty=10):
    return jm.app.create_job({"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(1), "quantity": qty,
                              "lpr": 50, "overage_pct": 0, "serial_mode": "manual", "start_serial": start})


@CASES
def test_a_typed_start_inside_an_odd_line_is_refused(jm, text, first, last):
    path = put(jm, jm.upc(1), text)
    before = open(path, encoding="utf-8").read()
    for n, start in enumerate((max(first, last - 500), last, max(1, first - 5) if first > 1 else 1)):      # inside, last serial, running into it
        res, code = manual(jm, n, start)
        assert code == 400 and "already used" in res["error"] and "OLD-1" in res["error"], (start, res)
        assert not jm.SS.range_conflicts(jm.upc(1), start, 10)["ok"]
    assert open(path, encoding="utf-8").read() == before


@CASES
def test_the_registry_itself_refuses_it_too(jm, text, first, last):
    """allocate_range checks again under the file lock, for a line another PC wrote a moment ago."""
    put(jm, jm.upc(1), text)
    with pytest.raises(jm.R.SerialOverlap):
        jm.R.allocate_range(jm.upc(1), "JOB-X", last - 3, 10)


@CASES
def test_automatic_serials_start_after_an_odd_line(jm, text, first, last):
    put(jm, jm.upc(1), text)
    assert jm.SS.next_start(jm.upc(1)) == last + 1
    assert jm.job(1)["job"]["start_serial"] == last + 1


@CASES
def test_a_typed_start_after_an_odd_line_still_works(jm, text, first, last):
    put(jm, jm.upc(1), text)
    res, code = manual(jm, 1, last + 1)
    assert code == 201 and res["job"]["start_serial"] == last + 1


def test_a_free_gap_below_an_odd_line_can_still_be_used(jm):
    put(jm, jm.upc(1), f"{TS} | OLD-1 | {B + 5000} | {B + 6000}")
    res, code = manual(jm, 1, B + 100)
    assert code == 201 and res["job"]["start_serial"] == B + 100


def test_an_offline_range_that_meets_an_odd_line_is_flagged(jm):
    upc = jm.upc(1)
    away = jm.config.SERIAL_REGISTRY_DIR + "_away"
    os.rename(jm.config.SERIAL_REGISTRY_DIR, away)
    jm.SS.registry_ok(force=True)
    jm.SS.reserve(upc, "JOB-9", 100, offline_start=B + 500)
    os.rename(away, jm.config.SERIAL_REGISTRY_DIR)
    put(jm, upc, f"{TS} | OLD-1 | {B + 1} | {B + 1000}")
    out = jm.SS.sync_pending()
    assert out["synced"] == 0 and out["conflicts"][0]["clashes_with"] == ["OLD-1"]


def test_lines_with_no_serials_block_nothing(jm):
    put(jm, jm.upc(1), "see Sam about this one", f"{TS} | JOB-1 | five thousand | ? | 0 | old", "2024 | JOB-2")
    assert jm.SS.next_start(jm.upc(1)) == jm.R.SERIAL_START_DEFAULT
    assert manual(jm, 1, 500)[1] == 201
