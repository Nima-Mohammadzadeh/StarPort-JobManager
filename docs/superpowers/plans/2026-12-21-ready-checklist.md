# Ready to run checklist Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task.

**Goal:** A new job can't start until its seven checks are closed, and it shows who closed each one.

**Architecture:** A new module `ready.py` owns the `job_ready` table, `jobs.ready_state` and every checklist rule. `app.py`
calls it when a job is made, edited, started or shown. The pages only show what the server returns.

**Tech Stack:** Flask, SQLite, plain JavaScript in Jinja templates, pytest. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-21-ready-checklist-design.md`

## Global Constraints
- Line keys, in order: `material`, `location`, `proof`, `layout`, `encoding`, `template`, `radius`.
- Location: Stage 1, Stage 2, Shelf. Encoding: Permalock, Locked, Not locked.
- By hand: proof "Proof is in the folder" / "No proof needed"; template "Made a new template" / "No template needed".
- A name is required for every tick, 40 characters.
- The migration takes the next free number when it is merged (9 today). No version bump.
- Tests run on a copy, never on the live database, and never start a printer.

## Review Focus
- Two PCs start and untick at once: the job never starts with an open line. `test_every_start_is_refused_with_one_line_open`
- A page opened before the update presses Start: a full sentence naming the open lines. Same test.
- The job is edited after it started: the saved checklist does not change. `test_a_started_job_keeps_its_checklist`
- A file is dropped in the Proof folder: the proof line stays open. `test_an_uploaded_file_does_not_close_the_proof_line`
- A backup from before this change is restored: new jobs keep their checklist. `test_restore_keeps_ticks_from_an_older_backup`

### Task 1: The checklist and its ticks
**Files:** create `ready.py`, `tests/test_ready.py`; modify `migrations.py`, `config.py`, `config.ini.example`, `app.py`,
`tests/conftest.py`.
**Produces:** `init_schema(conn)`, `view(conn, job, total=None, serials="") -> dict | None`, `attach(conn, jobs)`,
`tick(conn, job, line, answer, who, now) -> str`, `untick(conn, job, line) -> str`, `reopen(conn, job_id, lines) -> list[str]`,
`open_titles(view) -> list[str]`, `passed(conn, job, now)`, `ReadyError(ValueError)`; `POST /api/jobs/<id>/ready`,
`POST /api/jobs/<id>/proof`.
- [ ] Failing tests, code, passing tests: each line closes and opens, bad answers, Find proof, taking ticks back.

### Task 2: Block every start
**Files:** `app.py` (`api_job_edit`, `_set_rolls`, `api_roll_printer`, `api_rolls_done_through`), `tests/test_ready.py`.
**Produces:** 409 `{error, ready}`, before the hold question.
- [ ] Failing tests, code, passing tests, for each route with six and with seven lines closed.

### Task 3: Restore
**Files:** `restore_backup.py`, `tests/test_ready.py`.
- [ ] Failing tests, code, passing tests.

### Task 4: Desktop screens
**Files:** `templates/index.html`, `mock_demo/seed_demo.py`.
- [ ] Ready to run box in the job pane and Roll tracking, "can't start yet" window, table line, Hold for this.

### Task 5: Handheld
**Files:** `templates/floor.html`, `docs/floor-page.md`.
- [ ] "2 checks still open" on the job page and roll card, and the window that closes the four person lines.

### Task 6: Check and hand over
- [ ] All tests, browser check in a sandbox, `CHANGELOG.md`, merge into the shared folder.
