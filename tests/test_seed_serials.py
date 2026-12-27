"""
seed_serials.py: reads old encoding files, finds the highest serial used per UPC and, with --apply, records
it in the registry so the next job starts after it. It may only ever move a UPC's next serial forward.

The tool is loaded from the test install's own copy and writes to that install's registry only.
"""
import csv
import importlib
import os
import sys

import pytest
from openpyxl import Workbook


@pytest.fixture
def seed(jm):
    """seed_serials from this install's own copy, never the repo checkout (as conftest's JM.restore does)."""
    sys.modules.pop("tools.seed_serials", None)
    keep = list(sys.path)
    sys.path.insert(0, jm.root)
    try:
        mod = importlib.import_module("tools.seed_serials")
    finally:
        sys.path[:] = keep                                  # the tool also adds its own folder; take that out again
    assert os.path.realpath(mod.__file__) == os.path.realpath(os.path.join(jm.root, "tools", "seed_serials.py"))
    assert os.path.realpath(jm.config.SERIAL_REGISTRY_DIR).startswith(os.path.realpath(jm.root))
    yield mod
    sys.modules.pop("tools.seed_serials", None)


@pytest.fixture
def old(tmp_path):
    """A folder of old job files, next to the test install."""
    d = tmp_path / "old_jobs"
    d.mkdir()
    return d


# ── helpers ───────────────────────────────────────────────────────────────────
def epc_xlsx(path, upc, serials, header=("Roll", "EPC")):
    """An old encoding database: one EPC (SGTIN-96 hex) per row."""
    from jobmanager.output.generators import generate_epc
    os.makedirs(os.path.dirname(path), exist_ok=True)
    wb = Workbook()
    ws = wb.active
    if header:
        ws.append(list(header))
    for s in serials:
        ws.append([1, generate_epc(upc, s)])
    wb.save(path)
    wb.close()
    return path


def write_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    return path


def run(seed, monkeypatch, folder, *flags):
    monkeypatch.setattr(sys, "argv", ["seed_serials.py", str(folder), *flags])
    seed.main()


def registry_snapshot(jm):
    """Every file in the registry folder with its exact contents."""
    snap = {}
    for base, _dirs, files in os.walk(jm.config.SERIAL_REGISTRY_DIR):
        for f in files:
            with open(os.path.join(base, f), "rb") as fh:
                snap[os.path.relpath(os.path.join(base, f), jm.config.SERIAL_REGISTRY_DIR)] = fh.read()
    return snap


def mirror_count(jm):
    with jm.db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM serial_allocations").fetchone()[0]


def history_lines(jm, upc):
    return [(r["start"], r["end"], r["qty"]) for r in jm.R.read_records(upc) if r["job_number"] == "HISTORY"]


# ── scan_file ─────────────────────────────────────────────────────────────────
def test_scan_finds_the_highest_serial_in_an_xlsx_of_epcs(jm, seed, old):
    upc = jm.upc(1)
    path = epc_xlsx(str(old / "run1.xlsx"), upc, [26_000_000_150, 26_000_000_900, 26_000_000_151])
    assert seed.scan_file(path) == {upc: (26_000_000_900, 3)}


def test_scan_finds_epcs_in_an_xlsx_without_a_header(jm, seed, old):
    upc = jm.upc(2)
    path = epc_xlsx(str(old / "no_header.xlsx"), upc, [7_001, 7_250], header=None)
    assert seed.scan_file(path) == {upc: (7_250, 2)}


def test_scan_keeps_two_upcs_in_one_file_apart(jm, seed, old):
    from jobmanager.output.generators import generate_epc
    a, b = jm.upc(3), jm.upc(4)
    path = write_csv(str(old / "mixed.csv"), [["EPC"], [generate_epc(a, 500)], [generate_epc(b, 90_000)],
                                              [generate_epc(a, 650)], [generate_epc(b, 80_000)]])
    assert seed.scan_file(path) == {a: (650, 2), b: (90_000, 2)}


def test_scan_reads_serial_and_upc_columns_from_a_csv(jm, seed, old):
    a, b = jm.upc(5), jm.upc(6)
    path = write_csv(str(old / "serials.csv"), [["UPC", "Serial #", "Description"],
                                                [a, "26000000150", "shirt"],
                                                [a, "26,000,000,480", "shirt"],        # as Excel shows it
                                                [b, "1200", "hat"],
                                                [a, "26000000300", "shirt"]])
    assert seed.scan_file(path) == {a: (26_000_000_480, 3), b: (1_200, 1)}


def test_scan_takes_the_upc_from_the_file_name_when_there_is_no_upc_column(jm, seed, old):
    upc = jm.upc(7)
    path = write_csv(str(old / f"{upc} spring run.csv"), [["Serial"], ["101"], ["350"], ["349"]])
    assert seed.scan_file(path) == {upc: (350, 3)}


def test_scan_finds_nothing_in_a_file_without_serial_data(jm, seed, old):
    path = write_csv(str(old / "packing list.csv"), [["Carton", "Weight"], ["1", "12.5"], ["2", "11.0"]])
    assert seed.scan_file(path) == {}
    wb = Workbook()
    wb.active.append(["Notes", "call the customer"])
    wb.save(str(old / "notes.xlsx"))
    assert seed.scan_file(str(old / "notes.xlsx")) == {}


# ── main: preview ─────────────────────────────────────────────────────────────
def test_preview_writes_nothing(jm, seed, old, monkeypatch, capsys):
    known, fresh = jm.upc(10), jm.upc(11)
    jm.job(10)                                                      # a UPC the app already has a file for
    epc_xlsx(str(old / "a.xlsx"), known, [26_000_050_000])
    epc_xlsx(str(old / "b.xlsx"), fresh, [26_000_070_000])
    before, rows = registry_snapshot(jm), mirror_count(jm)
    nxt = jm.SS.next_start(known)
    run(seed, monkeypatch, old)
    assert registry_snapshot(jm) == before
    assert mirror_count(jm) == rows
    assert jm.SS.next_start(known) == nxt
    assert jm.SS.next_start(fresh) == jm.R.SERIAL_START_DEFAULT
    out = capsys.readouterr().out
    assert "PREVIEW" in out and "2 UPC(s) would move forward" in out


def test_a_missing_folder_stops_before_anything_is_read_or_written(jm, seed, old, monkeypatch):
    before = registry_snapshot(jm)
    with pytest.raises(SystemExit):
        run(seed, monkeypatch, old / "not_there", "--apply")
    assert registry_snapshot(jm) == before


# ── main: --apply ─────────────────────────────────────────────────────────────
def test_apply_records_the_highest_serial_found_for_a_new_upc(jm, seed, old, monkeypatch):
    upc = jm.upc(20)
    top = jm.R.SERIAL_START_DEFAULT + 40_000
    epc_xlsx(str(old / "Acme" / "job1" / "Data" / "db1.xlsx"), upc, [top - 500, top])
    epc_xlsx(str(old / "Acme" / "job2" / "Data" / "db2.xlsx"), upc, [top - 9_000])       # an older, lower run
    run(seed, monkeypatch, old, "--apply")
    assert history_lines(jm, upc) == [(jm.R.SERIAL_START_DEFAULT, top, 0)]
    assert jm.R.peek_next_start(upc) == top + 1
    assert jm.SS.next_start(upc) == top + 1


def test_the_first_job_after_apply_starts_after_the_serials_found(jm, seed, old, monkeypatch):
    upc = jm.upc(21)
    top = jm.R.SERIAL_START_DEFAULT + 12_345
    write_csv(str(old / "old.csv"), [["UPC", "Serial #"], [upc, str(top)], [upc, str(top - 1)]])
    run(seed, monkeypatch, old, "--apply")
    res = jm.job(21)
    assert res["job"]["start_serial"] == top + 1
    spans = sorted((r["start"], r["end"]) for r in jm.R.read_records(upc))
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))       # the job's range and the history never overlap


def test_apply_moves_a_upc_forward_past_what_the_app_already_gave_out(jm, seed, old, monkeypatch):
    upc = jm.upc(22)
    a = jm.job(22)
    top = a["serial_alloc"]["end"] + 5_000
    epc_xlsx(str(old / "later.xlsx"), upc, [top])
    run(seed, monkeypatch, old, "--apply")
    assert history_lines(jm, upc) == [(a["serial_alloc"]["end"] + 1, top, 0)]      # starts after the job, not inside it
    assert jm.SS.next_start(upc) == top + 1
    assert (a["job_number"], a["serial_alloc"]["start"], a["serial_alloc"]["end"]) in \
        [(r["job_number"], r["start"], r["end"]) for r in jm.R.read_records(upc)]


def test_apply_never_moves_a_upc_back(jm, seed, old, monkeypatch, capsys):
    upc = jm.upc(23)
    a = jm.job(23)
    b = jm.job(23, ticket="T23b")
    epc_xlsx(str(old / "inside.xlsx"), upc, [a["serial_alloc"]["start"] + 5, a["serial_alloc"]["end"]])
    low = jm.upc(24)                                                # a UPC the app never saw, with serials below its first one
    write_csv(str(old / "low.csv"), [["UPC", "Serial"], [low, "4500"]])
    before = registry_snapshot(jm)
    nxt = jm.SS.next_start(upc)
    assert nxt == b["serial_alloc"]["end"] + 1
    run(seed, monkeypatch, old, "--apply")
    assert registry_snapshot(jm) == before
    assert jm.SS.next_start(upc) == nxt
    assert jm.SS.next_start(low) == jm.R.SERIAL_START_DEFAULT
    assert "Nothing to change" in capsys.readouterr().out


def test_a_found_serial_equal_to_the_next_free_one_is_reserved(jm, seed, old, monkeypatch):
    """The serial the registry would hand out next is already on a tag: it must not be given out again."""
    upc = jm.upc(25)
    a = jm.job(25)
    nxt = a["serial_alloc"]["end"] + 1
    epc_xlsx(str(old / "edge.xlsx"), upc, [nxt])
    run(seed, monkeypatch, old, "--apply")
    assert jm.SS.next_start(upc) == nxt + 1
    assert history_lines(jm, upc) == [(nxt, nxt, 0)]


def test_a_found_serial_one_below_the_next_free_one_changes_nothing(jm, seed, old, monkeypatch):
    upc = jm.upc(26)
    a = jm.job(26)
    epc_xlsx(str(old / "edge.xlsx"), upc, [a["serial_alloc"]["end"]])
    before = registry_snapshot(jm)
    run(seed, monkeypatch, old, "--apply")
    assert registry_snapshot(jm) == before
    assert jm.SS.next_start(upc) == a["serial_alloc"]["end"] + 1


def test_applying_twice_is_safe(jm, seed, old, monkeypatch):
    fresh, known = jm.upc(27), jm.upc(28)
    a = jm.job(28)
    epc_xlsx(str(old / "fresh.xlsx"), fresh, [26_000_300_000])
    epc_xlsx(str(old / "known.xlsx"), known, [a["serial_alloc"]["end"] + 700])
    run(seed, monkeypatch, old, "--apply")
    first = registry_snapshot(jm)
    nexts = (jm.SS.next_start(fresh), jm.SS.next_start(known))
    assert nexts == (26_000_300_001, a["serial_alloc"]["end"] + 701)
    run(seed, monkeypatch, old, "--apply")
    assert registry_snapshot(jm) == first                           # not one more line
    assert (jm.SS.next_start(fresh), jm.SS.next_start(known)) == nexts
    assert len(history_lines(jm, fresh)) == 1 and len(history_lines(jm, known)) == 1


def test_apply_takes_the_highest_serial_across_all_the_files(jm, seed, old, monkeypatch):
    upc = jm.upc(29)
    top = jm.R.SERIAL_START_DEFAULT + 90_000
    epc_xlsx(str(old / "2023" / "run.xlsx"), upc, [top - 80_000])
    write_csv(str(old / "2024" / f"{upc}.csv"), [["Serial #"], [str(top)]])
    epc_xlsx(str(old / "2025" / "run.xlsx"), upc, [top - 10])
    run(seed, monkeypatch, old, "--apply")
    assert jm.SS.next_start(upc) == top + 1


def test_a_file_that_cannot_be_read_does_not_stop_the_others(jm, seed, old, monkeypatch):
    upc = jm.upc(30)
    with open(str(old / "broken.xlsx"), "wb") as fh:
        fh.write(b"this is not a workbook")
    epc_xlsx(str(old / "good.xlsx"), upc, [26_000_111_000])
    run(seed, monkeypatch, old, "--apply")
    assert jm.SS.next_start(upc) == 26_000_111_001


def test_seeded_history_reaches_the_app_database_on_the_next_start(jm, seed, old, monkeypatch):
    upc = jm.upc(31)
    top = jm.R.SERIAL_START_DEFAULT + 2_000
    epc_xlsx(str(old / "run.xlsx"), upc, [top])
    run(seed, monkeypatch, old, "--apply")
    assert mirror_count(jm) == 0                                    # the tool writes the registry only
    jm.app.serial_startup()
    with jm.db.connect() as c:
        rows = [tuple(r) for r in c.execute(
            'SELECT job_number, start, "end", registry_state FROM serial_allocations WHERE upc=?', (upc,))]
    assert rows == [("HISTORY", jm.R.SERIAL_START_DEFAULT, top, 1)]
    os.remove(os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt"))     # even if the file is then lost
    assert jm.SS.next_start(upc) == top + 1


# ── serial_registry.seed_last_used ────────────────────────────────────────────
def test_seed_last_used_records_history_for_a_new_upc(jm):
    upc = jm.upc(40)
    last = jm.R.SERIAL_START_DEFAULT + 999
    assert jm.R.seed_last_used(upc, last, "ran before this app, found in old.xlsx") == \
        {"changed": True, "next_start": last + 1}
    recs = jm.R.read_records(upc)
    assert [(r["job_number"], r["start"], r["end"], r["qty"], r["note"]) for r in recs] == \
        [("HISTORY", jm.R.SERIAL_START_DEFAULT, last, 0, "ran before this app, found in old.xlsx")]
    assert jm.R.peek_next_start(upc) == last + 1


def test_seed_last_used_continues_after_the_last_range_on_file(jm):
    upc = jm.upc(41)
    a = jm.job(41)
    last = a["serial_alloc"]["end"] + 300
    assert jm.R.seed_last_used(upc, last) == {"changed": True, "next_start": last + 1}
    assert history_lines(jm, upc) == [(a["serial_alloc"]["end"] + 1, last, 0)]
    assert jm.SS.next_start(upc) == last + 1


def test_seed_last_used_does_nothing_unless_it_moves_forward(jm):
    upc = jm.upc(42)
    a = jm.job(42)
    path = os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt")
    with open(path, "rb") as fh:
        before = fh.read()
    nxt = a["serial_alloc"]["end"] + 1
    for last in (a["serial_alloc"]["end"], a["serial_alloc"]["start"], 5, 0):
        assert jm.R.seed_last_used(upc, last) == {"changed": False, "next_start": nxt}
    with open(path, "rb") as fh:
        assert fh.read() == before
    assert jm.SS.next_start(upc) == nxt


def test_seed_last_used_below_the_first_serial_leaves_a_new_upc_alone(jm):
    upc = jm.upc(43)
    first = jm.R.SERIAL_START_DEFAULT
    assert jm.R.seed_last_used(upc, 4_500) == {"changed": False, "next_start": first}
    assert jm.R.seed_last_used(upc, first - 1) == {"changed": False, "next_start": first}
    assert not os.path.exists(os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt"))
    assert jm.SS.next_start(upc) == first


def test_seed_last_used_twice_writes_one_line(jm):
    upc = jm.upc(44)
    last = jm.R.SERIAL_START_DEFAULT + 50
    assert jm.R.seed_last_used(upc, last)["changed"] is True
    assert jm.R.seed_last_used(upc, last) == {"changed": False, "next_start": last + 1}
    assert len(jm.R.read_records(upc)) == 1


def test_seed_last_used_refuses_a_bad_upc(jm):
    before = registry_snapshot(jm)
    for bad in ("12345", "abcdefghijkl", "0081000000123", ""):
        with pytest.raises(ValueError):
            jm.R.seed_last_used(bad, jm.R.SERIAL_START_DEFAULT + 10)
    assert registry_snapshot(jm) == before
