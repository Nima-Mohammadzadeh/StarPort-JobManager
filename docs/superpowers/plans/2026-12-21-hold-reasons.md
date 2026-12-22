# Hold asks why Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task.

**Goal:** Every hold records why and who the job is waiting on, and shows it wherever the job shows.

**Architecture:** A new module `holds.py` owns the `job_holds` table and all hold rules. `app.py` calls it from the job
edit, job list, floor and roll routes. The pages only show what the server returns.

**Tech Stack:** Flask, SQLite, plain JavaScript in Jinja templates, pytest. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-21-hold-reasons-design.md`

## Global Constraints
- Reasons, in order: Material, Missing info, Proof, Setup error, Equipment, Quality, Customer change.
- Waiting on: required, 60 characters. What is missing: optional, 500 characters. Name: 40 characters.
- The migration takes the next free number when it is merged (the proof builder adds one too).
- No version bump. `CHANGELOG.md` gets its lines under Unreleased.
- Tests run on a copy, never on the live database, and never start a printer.

## Review Focus
- Two PCs hold or resume the same job at once: one open record, no error page. `test_only_one_open_record`
- A page opened before the update sends a hold with no reason: a clear message, nothing changes. `test_hold_needs_reason_and_who`
- Text typed into Waiting on contains HTML: shown as text. Browser check.
- A roll starts during a hold, then Resume: In Progress, not Pending. `test_resume_after_a_roll_started`
- A backup from before this change is restored: works, holds kept. `test_restore_keeps_holds_from_an_older_backup`

### Task 1: Hold records and the job edit route
**Files:** create `holds.py`, `tests/test_holds.py`; modify `migrations.py`, `app.py`, `tests/conftest.py`.
**Produces:** `REASONS`, `HoldError(ValueError)`, `init_schema(conn)`, `next_working_day(day)`, `working_days(start, now)`,
`clean(data) -> dict`, `view(conn, job) -> dict | None`, `attach(conn, jobs)`, `save(conn, job, hold, who, now) -> str | None`,
`end(conn, job_id, who, now) -> str`, `resume_to(conn, job) -> str`, `summary(hold) -> str`.
- [ ] Failing tests, code, passing tests: PATCH needs `hold`, change keeps the start time, resume target, ending.

### Task 2: Ask before starting a roll on a held job
**Files:** `app.py` (`_set_rolls`, `api_roll_printer`), `tests/test_holds.py`.
**Produces:** 409 `{error, hold}` unless `hold_ok: true`.
- [ ] Failing tests, code, passing tests, for the single, bulk and printer routes.

### Task 3: Needs attention and restore
**Files:** `attention.py`, `restore_backup.py`, `tests/test_attention.py`, `tests/test_holds.py`.
**Consumes:** `holds.view`, `holds.working_days`. **Produces:** actions `{"type": "hold"}` and `{"type": "hold_add"}`.
- [ ] Failing tests, code, passing tests.

### Task 4: Desktop screens
**Files:** `templates/index.html`, `tests/job_pane_test.js`, `mock_demo/seed_demo.py`.
- [ ] `askHold(job)` window, reason band, table line, attention buttons, Start anyway window.

### Task 5: Handheld
**Files:** `templates/floor.html`, `docs/floor-page.md`.
- [ ] Reason band on the job and roll card, Start anyway dialog.

### Task 6: Check and hand over
- [ ] All tests, browser check in a sandbox, `CHANGELOG.md`, merge into the shared folder.
