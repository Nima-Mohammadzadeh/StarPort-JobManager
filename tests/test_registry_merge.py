"""
import_old.py: bringing the old app's serial registry over. A UPC file the new app doesn't have is copied;
one it does have is merged line by line. Every line from either side must survive, so the next serial is
past everything either app ever gave out.

The tool is loaded from the test install's own copy; the "old app" is a folder next to it.
"""
import importlib
import os
import sqlite3
import sys

import pytest

HEADER = ("# UPC Serial Registry: {upc}\n# Initialized: 2024-03-01 08:00:00\n"
          "# Format: TIMESTAMP | JOB_NUMBER | START | END | QTY | NOTE\n#\n")


@pytest.fixture
def imp(jm):
    """import_old from this install's own copy, never the repo checkout (as conftest's JM.restore does)."""
    sys.modules.pop("tools.import_old", None)
    keep = list(sys.path)
    sys.path.insert(0, jm.root)
    try:
        mod = importlib.import_module("tools.import_old")
    finally:
        sys.path[:] = keep                                  # the tool also adds its own folder; take that out again
    assert os.path.realpath(mod.__file__) == os.path.realpath(os.path.join(jm.root, "tools", "import_old.py"))
    assert os.path.realpath(jm.config.SERIAL_REGISTRY_DIR).startswith(os.path.realpath(jm.root))
    yield mod
    sys.modules.pop("tools.import_old", None)


@pytest.fixture
def old(tmp_path):
    """The old app's serial_registry folder."""
    d = tmp_path / "old_app" / "serial_registry"
    d.mkdir(parents=True)
    return d


# ── helpers ───────────────────────────────────────────────────────────────────
def line(job, start, end, note="base", ts="2024-03-01 08:00:00"):
    return f"{ts} | {job} | {start} | {end} | {end - start + 1} | {note}"


def write(path, upc, lines, header=True):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        if header:
            fh.write(HEADER.format(upc=upc))
        for ln in lines:
            fh.write(ln + "\n")
    return str(path)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def data_lines(path):
    return [ln for ln in read(path).splitlines() if ln.strip() and not ln.startswith("#")]


def spans(path):
    """(job, start, end) for every line that parses."""
    out = []
    for ln in data_lines(path):
        parts = [p.strip() for p in ln.split("|")]
        try:
            out.append((parts[1], int(parts[2]), int(parts[3])))
        except (IndexError, ValueError):
            pass
    return out


def new_file(jm, upc):
    return os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt")


# ── read_registry ─────────────────────────────────────────────────────────────
def test_read_registry_splits_header_lines_from_ranges(jm, imp, old):
    upc = jm.upc(1)
    a, b = line("JOB-0001", 100, 199), line("JOB-0002", 200, 249, "+2%")
    path = write(old / f"{upc}.txt", upc, [a, "", b])
    header, rows = imp.read_registry(path)
    assert header == HEADER.format(upc=upc).splitlines()
    assert rows == [(100, 199, a), (200, 249, b)]


def test_read_registry_keeps_lines_it_cannot_parse(jm, imp, old):
    upc = jm.upc(2)
    good = line("JOB-0001", 100, 199)
    odd = ["typed in by hand, see Sam", "2023-01-01 | JOB-0009 | about 500 | 600 | 100 | old note", "JOB-0010 | 700"]
    path = write(old / f"{upc}.txt", upc, [odd[0], good, odd[1], odd[2]])
    _header, rows = imp.read_registry(path)
    assert [r[2] for r in rows] == [odd[0], good, odd[1], odd[2]]
    assert [r[:2] for r in rows] == [(0, 0), (100, 199), (0, 0), (0, 0)]


# ── merge_registry ────────────────────────────────────────────────────────────
def test_a_upc_the_new_app_does_not_have_is_copied(jm, imp, old):
    upc = jm.upc(10)
    src = write(old / f"{upc}.txt", upc, [line("JOB-0001", 26_000_000_001, 26_000_000_500)])
    dst = new_file(jm, upc)
    assert imp.merge_registry(src, dst, False) == "copied"
    assert read(dst) == read(src)
    assert jm.SS.next_start(upc) == 26_000_000_501


def test_identical_files_are_left_alone(jm, imp, old):
    upc = jm.upc(11)
    lines = [line("JOB-0001", 100, 199), line("JOB-0002", 200, 299)]
    src = write(old / f"{upc}.txt", upc, lines)
    dst = write(new_file(jm, upc), upc, lines)
    before = read(dst)
    assert imp.merge_registry(src, dst, False) == "same"
    assert read(dst) == before


def test_a_new_file_that_already_has_everything_is_left_alone(jm, imp, old):
    upc = jm.upc(12)
    shared = line("JOB-0001", 100, 199)
    src = write(old / f"{upc}.txt", upc, [shared])
    dst = write(new_file(jm, upc), upc, [shared, line("JOB-0500", 200, 299), "a hand-written line"])
    before = read(dst)
    assert imp.merge_registry(src, dst, False) == "same"
    assert read(dst) == before


def test_lines_only_the_old_app_has_are_merged_in(jm, imp, old):
    upc = jm.upc(13)
    shared = line("JOB-0001", 26_000_000_001, 26_000_000_100)
    old_only = [line("JOB-0002", 26_000_000_101, 26_000_000_300), line("JOB-0003", 26_000_000_901, 26_000_001_000)]
    new_only = [line("JOB-0500", 26_000_000_301, 26_000_000_900, ts="2026-02-02 09:00:00")]
    src = write(old / f"{upc}.txt", upc, [shared] + old_only)
    dst = write(new_file(jm, upc), upc, [shared] + new_only)
    assert imp.merge_registry(src, dst, False) == "merged"
    assert data_lines(dst) == [shared, old_only[0], new_only[0], old_only[1]]      # in serial order
    assert read(dst).startswith(HEADER.format(upc=upc))
    assert jm.R.peek_next_start(upc) == 26_000_001_001
    assert jm.SS.next_start(upc) == 26_000_001_001


def test_nothing_is_lost_in_a_merge(jm, imp, old):
    """Every range in either file is in the result, each shared line once, and the result is sorted."""
    upc = jm.upc(14)
    base = 26_000_000_001
    shared = [line(f"JOB-{n:04d}", base + n * 100, base + n * 100 + 99) for n in range(0, 40, 4)]
    old_only = [line(f"JOB-{n:04d}", base + n * 100, base + n * 100 + 99) for n in range(1, 40, 4)]
    new_only = [line(f"JOB-{n:04d}", base + n * 100, base + n * 100 + 99) for n in range(2, 40, 4)]
    src = write(old / f"{upc}.txt", upc, list(reversed(old_only)) + shared)          # the old file is not in order
    dst = write(new_file(jm, upc), upc, shared + new_only)
    wanted = set(spans(src)) | set(spans(dst))
    assert len(wanted) == 30
    assert imp.merge_registry(src, dst, False) == "merged"
    got = spans(dst)
    assert set(got) == wanted
    assert len(got) == len(wanted)
    assert [(s, e) for _j, s, e in got] == sorted((s, e) for _j, s, e in got)
    assert {(r["job_number"], r["start"], r["end"]) for r in jm.R.read_records(upc)} == wanted
    assert jm.SS.next_start(upc) == max(e for _j, _s, e in wanted) + 1


def test_the_next_serial_is_past_whichever_app_went_further(jm, imp, old):
    ahead_old, ahead_new = jm.upc(15), jm.upc(16)
    write(old / f"{ahead_old}.txt", ahead_old, [line("JOB-0001", 26_000_000_001, 26_000_900_000)])
    write(new_file(jm, ahead_old), ahead_old, [line("JOB-0500", 26_000_000_001, 26_000_000_100)])
    write(old / f"{ahead_new}.txt", ahead_new, [line("JOB-0001", 26_000_000_001, 26_000_000_100)])
    write(new_file(jm, ahead_new), ahead_new, [line("JOB-0500", 26_000_000_101, 26_000_700_000)])
    for upc in (ahead_old, ahead_new):
        assert imp.merge_registry(str(old / f"{upc}.txt"), new_file(jm, upc), False) == "merged"
    assert jm.SS.next_start(ahead_old) == 26_000_900_001
    assert jm.SS.next_start(ahead_new) == 26_000_700_001
    res = jm.job(15, upc=ahead_old)
    assert res["job"]["start_serial"] == 26_000_900_001


def test_lines_that_cannot_be_parsed_are_kept_from_both_files(jm, imp, old):
    upc = jm.upc(17)
    old_odd = ["serials 1-5000 used in 2019, per Sam", "2019-05-05 | JOB-0001 | five thousand | ? | 0 | old"]
    new_odd = ["DO NOT DELETE - checked with customer"]
    src = write(old / f"{upc}.txt", upc, [old_odd[0], line("JOB-0002", 300, 399), old_odd[1]])
    dst = write(new_file(jm, upc), upc, [line("JOB-0500", 100, 199), new_odd[0]])
    assert imp.merge_registry(src, dst, False) == "merged"
    kept = data_lines(dst)
    for ln in old_odd + new_odd:
        assert kept.count(ln) == 1
    assert spans(dst) == [("JOB-0500", 100, 199), ("JOB-0002", 300, 399)]
    assert len(kept) == 5
    assert jm.R.peek_next_start(upc) == 400                          # the odd lines don't hide the real ranges


def test_merging_again_changes_nothing(jm, imp, old):
    upc = jm.upc(18)
    src = write(old / f"{upc}.txt", upc, [line("JOB-0001", 100, 199), "a hand-written line"])
    dst = write(new_file(jm, upc), upc, [line("JOB-0500", 200, 299)])
    assert imp.merge_registry(src, dst, False) == "merged"
    once = read(dst)
    assert imp.merge_registry(src, dst, False) == "same"
    assert read(dst) == once


def test_a_merge_into_a_file_without_a_header_takes_the_old_header(jm, imp, old):
    upc = jm.upc(19)
    src = write(old / f"{upc}.txt", upc, [line("JOB-0001", 100, 199)])
    dst = write(new_file(jm, upc), upc, [line("JOB-0500", 200, 299)], header=False)
    assert imp.merge_registry(src, dst, False) == "merged"
    assert read(dst).startswith(HEADER.format(upc=upc))
    assert spans(dst) == [("JOB-0001", 100, 199), ("JOB-0500", 200, 299)]


def test_a_dry_run_says_what_would_happen_and_writes_nothing(jm, imp, old):
    copy_upc, merge_upc = jm.upc(20), jm.upc(21)
    src_copy = write(old / f"{copy_upc}.txt", copy_upc, [line("JOB-0001", 100, 199)])
    src_merge = write(old / f"{merge_upc}.txt", merge_upc, [line("JOB-0002", 100, 199)])
    dst_merge = write(new_file(jm, merge_upc), merge_upc, [line("JOB-0500", 200, 299)])
    before = read(dst_merge)
    assert imp.merge_registry(src_copy, new_file(jm, copy_upc), True) == "copied"
    assert not os.path.exists(new_file(jm, copy_upc))
    assert imp.merge_registry(src_merge, dst_merge, True) == "merged"
    assert read(dst_merge) == before


def test_the_old_file_is_never_changed(jm, imp, old):
    upc = jm.upc(22)
    src = write(old / f"{upc}.txt", upc, [line("JOB-0002", 300, 399), line("JOB-0001", 100, 199)])
    dst = write(new_file(jm, upc), upc, [line("JOB-0500", 200, 299)])
    before = read(src)
    assert imp.merge_registry(src, dst, False) == "merged"
    assert read(src) == before


# ── the whole tool ────────────────────────────────────────────────────────────
def old_database(folder):
    """The smallest old database the tool accepts: a jobs table with nothing in it."""
    c = sqlite3.connect(os.path.join(folder, "local.db"))
    c.execute("""CREATE TABLE jobs (id INTEGER PRIMARY KEY, job_number TEXT, job_ticket TEXT, title TEXT, customer TEXT,
                 status TEXT, upc TEXT, quantity INTEGER, lpr INTEGER, start_serial INTEGER, overage_pct REAL,
                 created_at TEXT, updated_at TEXT)""")
    c.commit(); c.close()


def test_after_an_import_new_jobs_start_past_everything_either_app_gave_out(jm, imp, old, monkeypatch, capsys):
    both, old_only, new_only = jm.upc(30), jm.upc(31), jm.upc(32)
    mine = jm.job(30)                                               # the new app already ran this UPC
    untouched = jm.job(32)
    top = mine["serial_alloc"]["end"] + 50_000
    write(old / f"{both}.txt", both, [line("JOB-0001", 26_000_000_001, 26_000_000_060),
                                       line("JOB-0002", mine["serial_alloc"]["end"] + 1, top)])
    write(old / f"{old_only}.txt", old_only, [line("JOB-0003", 26_000_000_001, 26_000_004_000)])
    old_database(os.path.dirname(str(old)))
    before = read(new_file(jm, new_only))
    monkeypatch.setattr(sys, "argv", ["import_old.py", os.path.dirname(str(old)), "--jobs", "none"])
    imp.main()
    assert "1 UPCs copied, 1 merged, 0 already up to date" in capsys.readouterr().out
    assert (mine["job_number"], mine["serial_alloc"]["start"], mine["serial_alloc"]["end"]) in spans(new_file(jm, both))
    assert ("JOB-0002", mine["serial_alloc"]["end"] + 1, top) in spans(new_file(jm, both))
    assert read(new_file(jm, new_only)) == before
    assert jm.job(30, ticket="T30b")["job"]["start_serial"] == top + 1
    assert jm.job(31)["job"]["start_serial"] == 26_000_004_001
    assert jm.job(32, ticket="T32b")["job"]["start_serial"] == untouched["serial_alloc"]["end"] + 1


def test_a_dry_run_of_the_whole_tool_leaves_the_registry_alone(jm, imp, old, monkeypatch):
    both, old_only = jm.upc(33), jm.upc(34)
    mine = jm.job(33)
    write(old / f"{both}.txt", both, [line("JOB-0002", mine["serial_alloc"]["end"] + 1, mine["serial_alloc"]["end"] + 900)])
    write(old / f"{old_only}.txt", old_only, [line("JOB-0003", 26_000_000_001, 26_000_004_000)])
    old_database(os.path.dirname(str(old)))
    before = read(new_file(jm, both))
    monkeypatch.setattr(sys, "argv", ["import_old.py", os.path.dirname(str(old)), "--dry-run"])
    imp.main()
    assert read(new_file(jm, both)) == before
    assert not os.path.exists(new_file(jm, old_only))
