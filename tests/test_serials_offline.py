"""
Serials while the registry folder (on the share) can't be reached, and what happens when it comes back.

Nothing here fakes the serial store: the registry folder is really moved away and put back, jobs are made
through create_job, and the checks read the registry files, the app database and the journal.
The promise under test: a serial is never given out twice, whatever order the records come back in.
"""
import os
from types import SimpleNamespace


# ── helpers ───────────────────────────────────────────────────────────────────
def make(jm, n, **kw):
    payload = {"customer": "Acme", "title": f"Item {n}", "job_ticket": f"OFF{n}", "upc": jm.upc(n),
               "quantity": 100, "lpr": 50, "overage_pct": 0, "created_by": "Pat", **kw}
    return jm.app.create_job(payload)


def made(jm, n, **kw):
    res, code = make(jm, n, **kw)
    assert code == 201, res
    return res


def share_drops(jm):
    """The registry folder can't be reached any more. Returns where it went."""
    reg = jm.config.SERIAL_REGISTRY_DIR
    away = reg + ".away"
    os.rename(reg, away)
    # registry_ok() remembers its last answer for a few seconds; ask again so the app sees it is gone
    assert jm.SS.registry_ok(force=True)[0] is False
    return away


def share_is_back(jm, away):
    reg = jm.config.SERIAL_REGISTRY_DIR
    assert not os.path.exists(reg), "the app made a new, empty registry folder while the share was away"
    os.rename(away, reg)
    assert jm.SS.registry_ok(force=True)[0] is True


def other_pc_writes(folder, upc, job_number, start, end, note="base"):
    """A line in <UPC>.txt exactly as the app writes it, put there by a PC that could still see the share."""
    path = os.path.join(folder, f"{upc}.txt")
    new = not os.path.isfile(path)
    with open(path, "a", encoding="utf-8") as fh:
        if new:
            fh.write(f"# UPC Serial Registry: {upc}\n# Initialized: 2026-01-05 10:00:00\n"
                     "# Format: TIMESTAMP | JOB_NUMBER | START | END | QTY | NOTE\n#\n")
        fh.write(f"2026-01-05 10:00:00 | {job_number} | {start} | {end} | {end - start + 1} | {note}\n")


def mirror(jm, upc):
    """The app database's own copy of the ranges for a UPC."""
    c = jm.db.open()
    try:
        return [dict(r) for r in c.execute("SELECT * FROM serial_allocations WHERE upc=? ORDER BY id", (upc,))]
    finally:
        c.close()


def row_for(jm, upc, job_number):
    rows = [r for r in mirror(jm, upc) if r["job_number"] == job_number]
    assert len(rows) == 1, rows
    return rows[0]


def in_registry(jm, upc, job_number=None):
    return [(r["job_number"], r["start"], r["end"]) for r in jm.R.read_records(upc)
            if job_number in (None, r["job_number"])]


def job_count(jm):
    with jm.db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def activity(jm):
    with jm.db.connect() as c:
        return [dict(r) for r in c.execute("SELECT kind, actor, message FROM activity ORDER BY id")]


def offline_job(jm, n, gap=0):
    """Job A made normally, then the share drops and job B takes a confirmed range while it is away."""
    upc = jm.upc(n)
    a = made(jm, n)
    away = share_drops(jm)
    start = a["serial_alloc"]["end"] + 1 + gap
    b = made(jm, n, job_ticket=f"OFF{n}b", offline_confirm=True, offline_start=start)
    return SimpleNamespace(upc=upc, a=a, b=b, away=away, start=start, end=start + 99)


def conflict(jm, n):
    """While job B's range waits in the app database, another PC gives part of the same range to its own
    job. Then the share comes back and the app tries to write what was waiting."""
    s = offline_job(jm, n)
    s.other = (s.start + 50, s.start + 249)
    other_pc_writes(s.away, s.upc, "JOB-7001", *s.other)
    share_is_back(jm, s.away)
    s.sync = jm.SS.sync_pending()
    s.row = row_for(jm, s.upc, s.b["job_number"])
    return s


def resolve(jm, row_id, **body):
    return jm.app.app.test_client().post(f"/api/serials/conflicts/{row_id}/resolve", json=body)


# ── the share is away ─────────────────────────────────────────────────────────
def test_without_the_registry_no_serials_are_given_until_a_start_is_confirmed(jm):
    upc = jm.upc(1)
    a = made(jm, 1)
    share_drops(jm)
    res, code = make(jm, 1, job_ticket="OFF1b")
    assert code == 423, res
    assert res["serial_offline"] is True
    assert res["next_known"] == a["serial_alloc"]["end"] + 1          # from the app database and the journal
    assert job_count(jm) == 1
    assert [r["job_number"] for r in mirror(jm, upc)] == [a["job_number"]]
    assert not os.path.exists(jm.config.SERIAL_REGISTRY_DIR)


def test_an_offline_job_is_recorded_as_waiting_with_the_range_asked_for(jm):
    upc = jm.upc(2)
    away = share_drops(jm)
    start = jm.R.SERIAL_START_DEFAULT + 5_000
    res = made(jm, 2, offline_confirm=True, offline_start=start)
    assert res["job"]["start_serial"] == start
    assert (res["serial_alloc"]["start"], res["serial_alloc"]["end"]) == (start, start + 99)
    assert res["serial_alloc"]["offline"] is True
    assert any("offline" in w for w in res["warnings"])
    row = row_for(jm, upc, res["job_number"])
    assert (row["start"], row["end"], row["qty"], row["registry_state"]) == (start, start + 99, 100, 0)
    assert "offline" in row["note"]
    with open(jm.SS.journal_path(), encoding="utf-8") as fh:
        journal = [ln for ln in fh if res["job_number"] in ln]
    assert len(journal) == 1 and str(start) in journal[0] and "waiting for registry" in journal[0]
    # nothing reached the registry, and no empty stand-in folder was made in its place
    assert not os.path.exists(jm.config.SERIAL_REGISTRY_DIR)
    assert not os.path.exists(os.path.join(away, f"{upc}.txt"))
    health = jm.SS.health()
    assert health["registry_ok"] is False and health["pending"] == 1 and health["conflicts"] == []


def test_an_offline_start_below_the_last_known_serial_is_refused(jm):
    upc = jm.upc(3)
    a = made(jm, 3)
    share_drops(jm)
    for start in (a["serial_alloc"]["start"], a["serial_alloc"]["end"]):
        res, code = make(jm, 3, job_ticket="OFF3b", offline_confirm=True, offline_start=start)
        assert code == 400, res
    assert job_count(jm) == 1
    assert [r["job_number"] for r in mirror(jm, upc)] == [a["job_number"]]


def test_offline_jobs_one_after_another_never_share_a_serial(jm):
    s = offline_job(jm, 4)
    res, code = make(jm, 4, job_ticket="OFF4c")
    assert code == 423 and res["next_known"] == s.end + 1              # the waiting range already counts
    res, code = make(jm, 4, job_ticket="OFF4c", offline_confirm=True, offline_start=s.end)
    assert code == 400, res
    c = made(jm, 4, job_ticket="OFF4c", offline_confirm=True, offline_start=s.end + 1)
    spans = sorted((r["start"], r["end"]) for r in mirror(jm, s.upc))
    assert spans == [(s.a["serial_alloc"]["start"], s.a["serial_alloc"]["end"]), (s.start, s.end),
                     (s.end + 1, s.end + 100)]
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))
    assert row_for(jm, s.upc, c["job_number"])["registry_state"] == 0


def test_a_specified_start_offline_is_checked_against_what_the_app_knows(jm):
    upc = jm.upc(5)
    a = made(jm, 5)
    first = a["serial_alloc"]["start"]
    b = made(jm, 5, job_ticket="OFF5b", serial_mode="manual", start_serial=first + 10_000)
    share_drops(jm)
    res, code = make(jm, 5, job_ticket="OFF5c", serial_mode="manual", start_serial=first + 50,
                     offline_confirm=True, offline_start=first + 50)
    assert code == 400 and a["job_number"] in res["error"]
    # an unused gap below the last serial is still fine, and waits like any other offline range
    c = made(jm, 5, job_ticket="OFF5c", serial_mode="manual", start_serial=first + 500,
             offline_confirm=True, offline_start=first + 500)
    row = row_for(jm, upc, c["job_number"])
    assert (row["start"], row["end"], row["registry_state"]) == (first + 500, first + 599, 0)
    assert jm.SS.next_start(upc) == b["serial_alloc"]["end"] + 1


def test_data_added_to_a_job_offline_waits_for_the_registry_too(jm):
    upc = jm.upc(6)
    a = made(jm, 6)
    away = share_drops(jm)
    res, code = jm.app.add_data(a["job"]["id"], {"quantity": 40, "added_by": "Pat"})
    assert code == 423 and res["serial_offline"] is True
    start = res["next_known"]
    assert start == a["serial_alloc"]["end"] + 1
    res, code = jm.app.add_data(a["job"]["id"], {"quantity": 40, "added_by": "Pat",
                                                 "offline_confirm": True, "offline_start": start})
    assert code == 201, res
    assert (res["addition"]["serial_start"], res["addition"]["serial_end"]) == (start, start + 39)
    waiting = [r for r in mirror(jm, upc) if r["registry_state"] == 0]
    assert [(r["start"], r["end"]) for r in waiting] == [(start, start + 39)]
    share_is_back(jm, away)
    assert jm.SS.sync_pending()["synced"] == 1
    assert (a["job_number"], start, start + 39) in in_registry(jm, upc)


# ── the share comes back ──────────────────────────────────────────────────────
def test_an_offline_range_is_written_when_the_share_is_back(jm):
    s = offline_job(jm, 10)
    share_is_back(jm, s.away)
    assert in_registry(jm, s.upc, s.b["job_number"]) == []            # not yet: it is still only waiting
    out = jm.SS.sync_pending()
    assert out["synced"] == 1 and out["conflicts"] == []
    assert in_registry(jm, s.upc) == [(s.a["job_number"], s.a["serial_alloc"]["start"], s.a["serial_alloc"]["end"]),
                                      (s.b["job_number"], s.start, s.end)]
    written = [r for r in jm.R.read_records(s.upc) if r["job_number"] == s.b["job_number"]][0]
    assert written["qty"] == 100 and "offline" in written["note"]
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == 1
    health = jm.SS.health()
    assert health["registry_ok"] is True and health["pending"] == 0 and health["conflicts"] == []
    assert jm.SS.next_start(s.upc) == s.end + 1


def test_an_offline_range_past_a_skipped_gap_is_written_as_asked(jm):
    s = offline_job(jm, 11, gap=1_000)
    share_is_back(jm, s.away)
    assert jm.SS.sync_pending()["synced"] == 1
    assert in_registry(jm, s.upc, s.b["job_number"]) == [(s.b["job_number"], s.start, s.end)]
    nxt = made(jm, 11, job_ticket="OFF11c")
    assert nxt["job"]["start_serial"] == s.end + 1


def test_syncing_again_writes_nothing_twice(jm):
    s = offline_job(jm, 12)
    share_is_back(jm, s.away)
    jm.SS.sync_pending()
    again = jm.SS.sync_pending()
    assert again == {"synced": 0, "conflicts": []}
    assert in_registry(jm, s.upc, s.b["job_number"]) == [(s.b["job_number"], s.start, s.end)]
    assert len(mirror(jm, s.upc)) == 2


def test_nothing_is_synced_while_the_share_is_still_away(jm):
    s = offline_job(jm, 13)
    assert jm.SS.sync_pending() == {"synced": 0, "conflicts": []}
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == 0
    assert not os.path.exists(jm.config.SERIAL_REGISTRY_DIR)
    assert in_registry(jm, s.upc) == []
    assert jm.SS.next_start(s.upc) == s.end + 1                        # still held by the app database and journal


def test_starting_the_app_with_the_share_back_writes_what_was_waiting(jm):
    s = offline_job(jm, 14)
    share_is_back(jm, s.away)
    jm.app.serial_startup()
    assert (s.b["job_number"], s.start, s.end) in in_registry(jm, s.upc)
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == 1
    assert jm.SS.health()["pending"] == 0


def test_the_next_job_after_a_sync_starts_after_the_offline_range(jm):
    s = offline_job(jm, 15)
    share_is_back(jm, s.away)
    jm.SS.sync_pending()
    nxt = made(jm, 15, job_ticket="OFF15c")
    assert nxt["job"]["start_serial"] == s.end + 1
    assert row_for(jm, s.upc, nxt["job_number"])["registry_state"] == 1


def test_a_job_made_before_the_sync_still_starts_after_the_offline_range(jm):
    """The share is back but the waiting range has not been written yet: the registry file alone would hand
    out the same serials again."""
    s = offline_job(jm, 16)
    share_is_back(jm, s.away)
    nxt = made(jm, 16, job_ticket="OFF16c")
    assert nxt["job"]["start_serial"] == s.end + 1
    out = jm.SS.sync_pending()
    assert out["synced"] == 1 and out["conflicts"] == []


# ── two PCs used the same serials ─────────────────────────────────────────────
def test_an_offline_range_another_pc_also_used_is_flagged_not_written(jm):
    s = conflict(jm, 20)
    assert s.sync["synced"] == 0
    assert [(c["job_number"], c["start"], c["end"], c["clashes_with"]) for c in s.sync["conflicts"]] == \
        [(s.b["job_number"], s.start, s.end, ["JOB-7001"])]
    assert s.row["registry_state"] == -1
    assert in_registry(jm, s.upc, s.b["job_number"]) == []             # never written over the other PC's line
    assert ("JOB-7001", *s.other) in in_registry(jm, s.upc)
    health = jm.SS.health()
    assert health["pending"] == 0
    assert [(c["id"], c["upc"], c["job_number"], c["start"], c["end"]) for c in health["conflicts"]] == \
        [(s.row["id"], s.upc, s.b["job_number"], s.start, s.end)]
    cl = jm.app.app.test_client()
    assert [c["id"] for c in cl.get("/api/serials/health").get_json()["conflicts"]] == [s.row["id"]]
    shown = {r["job_number"]: r for r in cl.get(f"/api/serials/{s.upc}").get_json()["rows"]}
    assert shown[s.b["job_number"]]["state"] == "CONFLICT" and shown[s.b["job_number"]]["in_registry"] is False


def test_a_range_that_only_touches_the_other_pcs_range_is_no_conflict(jm):
    s = offline_job(jm, 21)
    other_pc_writes(s.away, s.upc, "JOB-7001", s.end + 1, s.end + 200)
    share_is_back(jm, s.away)
    out = jm.SS.sync_pending()
    assert out["synced"] == 1 and out["conflicts"] == []
    assert jm.SS.next_start(s.upc) == s.end + 201


def test_a_conflict_stays_flagged_until_someone_reviews_it(jm):
    s = conflict(jm, 22)
    assert jm.SS.sync_pending() == {"synced": 0, "conflicts": []}      # not waiting any more, so not retried
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == -1
    assert [c["id"] for c in jm.SS.health()["conflicts"]] == [s.row["id"]]


def test_the_next_serial_is_past_both_sides_of_a_conflict(jm):
    s = conflict(jm, 23)
    top = max(s.end, s.other[1])
    assert jm.SS.next_start(s.upc) == top + 1
    nxt = made(jm, 23, job_ticket="OFF23c")
    assert nxt["job"]["start_serial"] == top + 1


def test_a_conflict_found_at_startup_is_put_in_the_activity_log(jm):
    s = offline_job(jm, 24)
    other_pc_writes(s.away, s.upc, "JOB-7001", s.start, s.end)
    share_is_back(jm, s.away)
    jm.app.serial_startup()
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == -1
    logged = [a["message"] for a in activity(jm) if a["kind"] == "serial_conflict"]
    assert len(logged) == 1
    assert s.b["job_number"] in logged[0] and "JOB-7001" in logged[0] and s.upc in logged[0]


def test_resolving_a_conflict_keeps_the_range_recorded(jm):
    s = conflict(jm, 25)
    r = resolve(jm, s.row["id"], operator="Dana", note="rolls checked, none shipped")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["success"] is True and body["health"]["conflicts"] == []
    row = row_for(jm, s.upc, s.b["job_number"])
    assert (row["start"], row["end"], row["registry_state"]) == (s.start, s.end, 1)
    assert "Dana" in row["note"] and "rolls checked, none shipped" in row["note"]
    written = [r for r in jm.R.read_records(s.upc) if r["job_number"] == s.b["job_number"]]
    assert [(w["start"], w["end"], w["qty"]) for w in written] == [(s.start, s.end, 100)]
    assert "Dana" in written[0]["note"] and "rolls checked, none shipped" in written[0]["note"]
    assert ("JOB-7001", *s.other) in in_registry(jm, s.upc)            # the other PC's line is untouched
    assert any(a["kind"] == "serials" and a["actor"] == "Dana" and s.b["job_number"] in a["message"]
               for a in activity(jm))


def test_the_next_serial_never_goes_down_when_a_conflict_is_resolved(jm):
    s = conflict(jm, 26)
    before = jm.SS.next_start(s.upc)
    assert resolve(jm, s.row["id"], operator="Dana", note="checked").status_code == 200
    assert jm.SS.next_start(s.upc) >= before
    assert jm.SS.next_start(s.upc) == max(s.end, s.other[1]) + 1
    # both ranges stay used: neither can be picked by hand, and the next automatic job starts after them
    assert jm.SS.range_conflicts(s.upc, s.start, 10)["ok"] is False
    assert jm.SS.range_conflicts(s.upc, s.other[1] - 5, 10)["ok"] is False
    nxt = made(jm, 26, job_ticket="OFF26c")
    assert nxt["job"]["start_serial"] >= before
    assert nxt["job"]["start_serial"] == max(s.end, s.other[1]) + 1


def test_resolving_needs_a_name_and_a_note(jm):
    s = conflict(jm, 27)
    for body in ({}, {"operator": "Dana"}, {"note": "checked"}, {"operator": " ", "note": "checked"}):
        assert resolve(jm, s.row["id"], **body).status_code == 400
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == -1
    assert in_registry(jm, s.upc, s.b["job_number"]) == []


def test_a_conflict_cannot_be_resolved_twice(jm):
    s = conflict(jm, 28)
    assert resolve(jm, s.row["id"], operator="Dana", note="checked").status_code == 200
    again = resolve(jm, s.row["id"], operator="Dana", note="checked again")
    assert again.status_code == 400 and "already resolved" in again.get_json()["error"]
    assert len(in_registry(jm, s.upc, s.b["job_number"])) == 1         # one line, not two
    assert resolve(jm, 99_999, operator="Dana", note="no such row").status_code == 400


def test_a_conflict_cannot_be_resolved_while_the_share_is_away(jm):
    s = conflict(jm, 29)
    share_drops(jm)
    r = resolve(jm, s.row["id"], operator="Dana", note="checked")
    assert r.status_code == 423, r.get_json()
    assert row_for(jm, s.upc, s.b["job_number"])["registry_state"] == -1
    assert not os.path.exists(jm.config.SERIAL_REGISTRY_DIR)


# ── /api/serials/<upc>/check ──────────────────────────────────────────────────
def check(jm, upc, **args):
    return jm.app.app.test_client().get(f"/api/serials/{upc}/check", query_string=args)


def test_check_says_which_job_a_recorded_range_belongs_to(jm):
    upc = jm.upc(40)
    a = made(jm, 40)
    first, last = a["serial_alloc"]["start"], a["serial_alloc"]["end"]
    assert check(jm, upc, start=first, end=last).get_json() == {"covered": True, "jobs": [a["job_number"]]}
    assert check(jm, upc, start=first + 10, end=first + 20).get_json() == {"covered": True, "jobs": [a["job_number"]]}


def test_check_says_serials_nobody_used_are_not_covered(jm):
    upc = jm.upc(41)
    a = made(jm, 41)
    last = a["serial_alloc"]["end"]
    assert check(jm, upc, start=last + 1, end=last + 50).get_json() == {"covered": False, "jobs": []}
    # half in, half out: not covered, but the job it runs into is named
    assert check(jm, upc, start=last - 10, end=last + 10).get_json() == {"covered": False, "jobs": [a["job_number"]]}
    assert check(jm, jm.upc(4141), start=1, end=10).get_json() == {"covered": False, "jobs": []}


def test_check_follows_a_range_across_two_jobs(jm):
    upc = jm.upc(42)
    a = made(jm, 42)
    b = made(jm, 42, job_ticket="OFF42b")
    got = check(jm, upc, start=a["serial_alloc"]["end"] - 5, end=b["serial_alloc"]["start"] + 5).get_json()
    assert got == {"covered": True, "jobs": sorted([a["job_number"], b["job_number"]])}


def test_check_needs_a_start_and_an_end(jm):
    upc = jm.upc(43)
    assert check(jm, upc).status_code == 400
    assert check(jm, upc, start=5).status_code == 400
    assert check(jm, upc, start="five", end=10).status_code == 400


# ── registry_gaps: jobs that used serials past the end of their registry file ──
def registry_file(jm, upc):
    return os.path.join(jm.config.SERIAL_REGISTRY_DIR, f"{upc}.txt")


def drop_last_line(path):
    """An older copy of a registry file: the newest line is not in it."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines[:-1]) + "\n")


def test_a_job_inside_its_registry_file_is_not_a_gap(jm):
    made(jm, 50)
    made(jm, 50, job_ticket="OFF50b")
    made(jm, 51)
    assert jm.SS.registry_gaps() == []


def test_a_job_past_the_end_of_its_registry_file_is_reported(jm):
    upc = jm.upc(52)
    a = made(jm, 52)
    b = made(jm, 52, job_ticket="OFF52b")
    drop_last_line(registry_file(jm, upc))
    assert jm.SS.registry_gaps() == [{"upc": upc, "jobs_end": b["serial_alloc"]["end"],
                                      "registry_end": a["serial_alloc"]["end"]}]


def test_a_job_whose_registry_file_is_missing_is_reported(jm):
    upc = jm.upc(53)
    a = made(jm, 53)
    os.remove(registry_file(jm, upc))
    assert jm.SS.registry_gaps() == [{"upc": upc, "jobs_end": a["serial_alloc"]["end"], "registry_end": None}]


def test_only_the_upc_with_the_gap_is_reported(jm):
    made(jm, 54)
    b = made(jm, 55)
    os.remove(registry_file(jm, jm.upc(55)))
    assert [g["upc"] for g in jm.SS.registry_gaps()] == [jm.upc(55)]
    assert jm.SS.registry_gaps()[0]["jobs_end"] == b["serial_alloc"]["end"]


def test_startup_counts_the_gaps_and_the_next_job_still_starts_after_them(jm):
    """Worst case: the registry file, the app database's copy and the journal are all gone for a UPC, and
    only the job itself says which serials it used."""
    upc = jm.upc(56)
    a = made(jm, 56)
    os.remove(registry_file(jm, upc))
    os.remove(jm.SS.journal_path())
    with jm.db.connect() as c:
        c.execute("DELETE FROM serial_allocations WHERE upc=?", (upc,))
        c.commit()
    jm.app.serial_startup()
    assert jm.app.app.test_client().get("/api/serials/health").get_json()["registry_gaps"] == 1
    assert jm.SS.next_start(upc) == a["serial_alloc"]["end"] + 1
    nxt = made(jm, 56, job_ticket="OFF56b")
    assert nxt["job"]["start_serial"] == a["serial_alloc"]["end"] + 1
