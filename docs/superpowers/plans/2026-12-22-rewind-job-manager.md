# Rewind Marks and Reprints (Job Manager part) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewind operators check labels against a roll, mark bad ones, send them for reprint and finish the roll on `/rewind`; encoders see the results in Job Manager.

**Architecture:** A new `reprints.py` owns the tables and rules, `reprint_file.py` builds one file with no database access, and `app.py` holds thin routes and a background worker. The page's decision logic (verdicts, burst rule, ranges, outbox) lives in `static/rewind_core.js` so Node can test it; `templates/rewind.html` draws it.

**Tech Stack:** Python, Flask, SQLite, openpyxl, plain JavaScript. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-22-rewind-app-design.md`, "Order of work" step 1. The scanner check and Android app get their own plan afterwards.

## Global Constraints

- Follow `CLAUDE.md`: never touch `local.db`, `serial_registry/`, `backups/`, a real `config.ini`, `Z:` or port 5050. Use the sandbox (5051) and the `jm` test fixture.
- No new serials are taken. A job's original data files are never changed.
- A reprint file never contains a row that was not marked.
- Marking needs: `job_type` standard, a UPC, no `data_sheet`, and `serial_end - serial_start + 1 == quantity` on the roll.
- `/floor`, and `/rewind` scans made without a roll being rewound, behave as today.
- Buttons at least 44px high; main buttons on screen at 360x640 and 320x533.
- No pop-ups or sounds on the desktop. Escape all names, reasons and scanned text with `esc()`.
- Commits follow the `write-pull-request` skill (`Area: imperative summary`, 60 characters or fewer) plus the session's attribution trailer.
- Test command (`<scratch>` is a temp folder): `python -m pytest -q -o tmp_path_retention_policy=none --basetemp=<scratch>/pt <files>`
- Node is not on this PC's PATH, so Node tests would skip silently. First run `export PATH="$HOME/Documents/rfid-dev/tools/node-v24.15.0-win-x64:$PATH"` in Git Bash.

## Review Focus

1. A roll is reset while its reprint file is being built: the finished file must not hold that roll's labels (Task 4).
2. Someone left a second copy of the data file in `Data`: identical rows count once, differing rows fail with both file names (Task 3).
3. The device cannot save a mark (storage full or blocked): the operator is told, and the mark is not shown as saved (Task 6).
4. The operator changes name while marks wait to send: each mark keeps the name it was made under (Task 6).
5. A fast double tap on Mark bad, Send or Finish: one mark, one request, one activity line (Tasks 2 and 7).

## File Structure

| File | Responsibility |
|---|---|
| `reprints.py` (new) | Tables, marks, drafts, requests, statuses. Takes a connection; never opens files |
| `reprint_file.py` (new) | Finds rows by EPC and writes a verified file. No database access |
| `static/rewind_core.js` (new) | Pure page logic: verdicts, burst rule, range, outbox |
| `app.py` | Routes, settings, worker thread, archive and roll rules |
| `migrations.py`, `restore_backup.py` | Step 13, and running it on restored backups |
| `templates/rewind.html`, `templates/index.html` | Operator screens; desktop screens |
| `mock_demo/` | Rewinder names, demo reprints, `--lan` |

---

### Task 1: Tables, rewinder names and database ID

**Files:** Create `reprints.py`, `tests/test_reprints.py`. Modify `migrations.py`, `restore_backup.py:445`, `app.py`, `templates/index.html` (Settings, Tablets and handhelds), `tests/conftest.py` (`APP_MODULES`).

**Interfaces, produces:**
- `reprints.init_schema(conn)`, safe to run twice. Imported in `app.py` as `REPRINTS`.
- `reprint_requests(id, job_id, seq, status, created_by, created_at, sent_by, sent_at, files, error, printed_by, printed_at, rev)`: `seq` is NULL until Send, `files` is a JSON list of full paths, `rev` starts at 0 and rises by 1 on every change to the request or its items.
- `reprint_items(id, request_id, uid UNIQUE, roll_number, serial_from, serial_to, reason, marked_by, marked_at)`.
- `job_rolls.rewound_at`, `job_rolls.rewound_by`; `_meta` row `db_id` (a UUID).
- `GET /api/rewind/config` returns `{"rewinders": [...], "db_id": "..."}`.

- [ ] **Step 1: Write failing tests**
  - `test_schema`: both tables and both columns exist; `PRAGMA user_version` is 13; deleting a job removes its requests and items.
  - `test_one_draft_per_rewinder`: a second `draft` for the same job and `created_by` raises `sqlite3.IntegrityError`; another name, differing by more than case, is allowed.
  - `test_db_id_survives`: `_v13_reprints` run twice leaves `db_id` unchanged.
  - `test_rewinder_names`: saving `"Dana\n dana ,Lee"` through `/api/settings` gives `rewinders == ["Dana", "Lee"]`; encoder names are unchanged.
  - In `tests/test_restore.py`, `test_restore_keeps_reprints`: a sent request, its items and `rewound_at` survive backup and restore; a version 12 backup restores and gains the tables.
- [ ] **Step 2:** Run `tests/test_reprints.py tests/test_restore.py`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** Add `(13, "rewind: reprint requests and rewound rolls", _v13_reprints)`. If 13 is taken when this is built, use the next free number. Both foreign keys use `ON DELETE CASCADE`. Enforce one draft with a partial unique index on `(job_id, created_by COLLATE NOCASE) WHERE status='draft'`. Add `_v13_reprints` to the restore loop. The `rewinders` setting reuses `clean_encoders`. Copy the Encoders panel for a "Rewinders (rewind page)" panel.
- [ ] **Step 4:** Run the same files plus `tests/test_migrations.py`. Expected: pass.
- [ ] **Step 5: Commit** `Rewind: add reprint tables and rewinder names`.

### Task 2: Marks, drafts and Send

**Files:** Modify `reprints.py`, `app.py`. Test `tests/test_reprints.py`.

**Interfaces**
- Consumes: Task 1 tables; `_lookup(conn, raw, job_id)`, `_lock_job`, `generate_epc(upc, serial)`.
- Produces in `reprints.py`:
  - `REASONS = ["No read", "Bad print", "Damaged", "Other"]`; `class ReprintError(ValueError)`
  - `can_mark(job, roll) -> bool`
  - `add_mark(conn, job, roll, uid, serial_a, serial_b, reason, who, now) -> dict`: `{uid, roll_number, serial_from, serial_to, label_from, label_to, reason, warning}`
  - `remove_mark(conn, job_id, uid, who) -> bool` (own draft only)
  - `send(conn, job_id, who, now) -> dict` (the request, now `building`)
  - `view(conn, job) -> list[dict]`: newest first, each with `items` as above plus `labels`, `rolls`, `status`, `files`, `error`
- Routes:
  - `POST /api/jobs/<id>/reprints/marks` with `{uid, db_id, roll_number, epc_from, epc_to?, reason?, operator}`
  - `DELETE /api/jobs/<id>/reprints/marks/<uid>` with `{operator}`
  - `POST /api/jobs/<id>/reprints/send` with `{operator}`
  - `GET /api/jobs/<id>/reprints` returns `{"requests": [...]}`
  - Refusals are 400 or 409 with `{"error": "..."}`, so the page can tell "refused" from "no connection". `can_mark` is added to each roll in `GET /api/rewind/jobs/<id>`.

- [ ] **Step 1: Write failing tests**
  - `test_mark_one_and_range`: labels 10 then 4 give `label_from 4`, `label_to 10`.
  - `test_same_uid_once`: the same body posted twice returns the same mark and one row, including after Send.
  - `test_refusals`, each adding no row: tag from another roll, another job, not issued, a TID; range ends on two rolls; a label or overlapping range already in own draft; unknown reason; no operator; wrong `db_id`; archived or cancelled job; GO2 job; a roll whose serial span differs from its quantity.
  - `test_warns_when_elsewhere`: a label in Lee's draft, or in a `building`, `ready` or `failed` request, is accepted with a `warning` naming the draft's owner or "Reprint 1". One in a `printed` request gives none.
  - `test_two_rewinders`: Dana and Lee mark one job; Dana's Send leaves Lee's draft alone. Sent requests are numbered 1, 2.
  - `test_send_twice`: the second Send is refused with "Nothing to send." and there is one request and one activity line.
  - `test_no_serials_taken`: the serial store's ranges are identical before and after mark and Send.
  - `test_stamp_changes`: `/api/stamp` changes after a mark, a removal and a Send.
- [ ] **Step 2:** Run. Expected: the new tests fail.
- [ ] **Step 3: Implement.** Take the write lock before checking and inserting. Get serials from `_lookup` results, never from the page. `reason` "Other" may carry text as `Other: <text>`, 80 characters at most. A mark logs no activity; Send logs `<job label>: Reprint 1 sent, 9 labels from rolls 3, 7`. Extend the `/api/stamp` query with the item count, the highest item ID and the sum of `rev`.
- [ ] **Step 4:** Run. Expected: pass.
- [ ] **Step 5: Commit** `Rewind: save marks and send reprint requests`.

### Task 3: Build the reprint file

**Files:** Create `reprint_file.py`, `tests/test_reprint_file.py`. Modify `tests/conftest.py` (`APP_MODULES`).

**Interfaces**
- Consumes: `data_rolls.list_files`, `data_rolls.guess_columns`.
- Produces: `build(job_dir: str, seq: int, epcs: list[str], rolls: list[int]) -> list[str]` (full paths), and `class ReprintFileError(Exception)` whose text is shown to people. `epcs` is in label order.

- [ ] **Step 1: Write failing tests**
  - `test_exact_rows_xlsx`: marking serials 5, 6 and 40 gives the header and exactly those rows in that order, with the same cell values and types.
  - `test_exact_rows_csv`: a UPC with a leading zero and a quoted comma come through unchanged, with the same delimiter.
  - `test_split_and_added_files`: labels from `_DB1`, `_DB2` and `_ADD1` with the same columns give one file.
  - `test_different_columns`: two sources with different headers give two files, the second ending ` (2)`.
  - `test_copy_in_folder`: an identical second copy still gives one row per label; if the copies differ, it raises and names both files.
  - `test_failures`: missing folder, and a label not found (message includes its last 5 EPC characters) both raise and leave nothing in `Reprints`.
  - `test_unrelated_file_ignored`: a file with no EPC column or an unreadable one does not fail a build when every label is found elsewhere. If a label is missing, the message names the unreadable file.
  - `test_sources_untouched`: SHA-256 of every file in `Data` is the same before and after.
- [ ] **Step 2:** Run `tests/test_reprint_file.py`. Expected: fail, no module.
- [ ] **Step 3: Implement.** Read rows with their raw values, not through `data_rolls.iter_rows`, which turns everything into text. Match on the trimmed, upper-case full EPC. Open Excel files `read_only=True` and stream them, since files can hold about a million rows. Write `Reprints/Reprint <seq> - rolls 3, 7.<ext>`; beyond 8 rolls use `rolls <first> to <last>`. `.xlsm` becomes `.xlsx`. Write to a temporary name, reopen it, compare its EPC list with the expected list, then `os.replace`.
- [ ] **Step 4:** Run. Expected: pass.
- [ ] **Step 5: Commit** `Reprints: build a file with only the marked labels`.

### Task 4: Background worker, Printed and Retry

**Files:** Modify `reprints.py`, `app.py`. Test `tests/test_reprints.py`.

**Interfaces**
- Consumes: `reprint_file.build`, `reprints.send`.
- Produces: `app.build_reprints() -> int` (builds everything waiting, returns how many it finished; tests call it directly), `start_reprint_worker()` beside `start_auto_archive()`, `POST /api/reprints/<rid>/printed` and `POST /api/reprints/<rid>/retry`, both with `{operator}`.

- [ ] **Step 1: Write failing tests**
  - `test_build_ready`: after Send and `build_reprints()`, the status is `ready`, the files exist and hold exactly the marked EPCs, and the activity log says so.
  - `test_build_failed_then_retry`: with the job folder renamed the status is `failed` with a reason; after restoring it, Retry then `build_reprints()` gives `ready`.
  - `test_restart_while_building`: a row left at `building` is built by a fresh `build_reprints()`.
  - `test_changed_during_build`: patch `reprint_file.build` to delete an item and raise `rev` on its first call. The result comes from a second build without that label.
  - `test_one_bad_request_does_not_stop_others`: an unexpected exception in the first request marks it `failed`; the second becomes `ready`.
  - `test_printed`: only `ready` can become `printed`; a repeat changes nothing and adds no activity line.
- [ ] **Step 2:** Run. Expected: the new tests fail.
- [ ] **Step 3: Implement.** Hold no database connection while building. Save `ready` or `failed` only `WHERE rev=?` with the value read at the start; if no row changed, delete the new files and build again. When a rebuild gives different names, delete the old files; if one is locked, the status is `failed` with "Close <file name>, then Retry." A `threading.Event` wakes the worker on Send and Retry, with a 60 second fallback check.
- [ ] **Step 4:** Run. Expected: pass.
- [ ] **Step 5: Commit** `Reprints: build files in the background`.

### Task 5: Rewound rolls, resets and archiving

**Files:** Modify `reprints.py`, `app.py` (`_set_rolls`, `api_rolls_from_data`, `auto_archive_completed`, `api_rewind_jobs`, `api_rewind_job`), `templates/index.html` (roll reset). Test `tests/test_rewound.py` (new); update archive expectations in `tests/test_status_roll_sync.py` and `tests/test_roll_state_regressions.py`.

**Interfaces, produces:**
- `POST /api/jobs/<id>/rolls/<n>/rewound` with `{operator, undo?: bool, not_done_ok?: bool}`.
- `rewound_at`, `rewound_by` and `bad_labels` on each roll in `/api/rewind/jobs/<id>` and `/api/jobs/<id>`; `roll_rewound` in the job lists.
- `reprints.drop_roll_marks(conn, job_id, roll_numbers, now) -> int` and `reprints.unprinted_labels(conn, job_id, roll_numbers) -> int`.

- [ ] **Step 1: Write failing tests**
  - `test_finish_and_undo`: Finish saves name and time; a repeat adds no second activity line; undo clears both; the encoding status never changes.
  - `test_finish_before_encoding_done`: refused with 409 and `not_done: true`; accepted with `not_done_ok`.
  - `test_finish_any_job_type`: works on GO2 and CDO rolls.
  - `test_reopen`: a complete, rewound roll set to running loses its rewound mark but keeps its reprint marks.
  - `test_reset_asks`: setting a roll with 3 waiting labels to pending returns 409 with `reprint_labels: 3` and changes nothing. With `reprints_ok: true` its marks go from drafts and unprinted requests, a `ready` request returns to `building`, one left empty becomes `cancelled` with its files deleted, and `printed` requests are untouched. Check both the single and bulk routes.
  - `test_replace_rolls_refused`: building rolls from a data file gives 409 when a roll has marks or is rewound.
  - `test_auto_archive`, with the setting at 32 hours, all rolls encoded: rewound at 33 h archives; not rewound at 33 h stays; not rewound at 169 h archives; a draft, `building`, `ready` or `failed` request stays even at 169 h; setting 0 never archives; setting 200 waits the full 200 h.
  - `test_completed_list`: 45 completed jobs from the last 7 days not yet rewound are all in `view=done`; older ones still count toward the limit of 40.
- [ ] **Step 2:** Run. Expected: the new tests fail.
- [ ] **Step 3: Implement.** `bad_labels` counts labels, not marks, over all requests except cancelled. In `index.html`, a reset that gets `reprint_labels` asks "3 labels on this roll are marked for reprint. Resetting removes them. Continue?" and retries with `reprints_ok`. Archived and cancelled jobs refuse Finish through `_roll_edit_blocked`.
- [ ] **Step 4:** Run `tests/test_rewound.py tests/test_status_roll_sync.py tests/test_roll_state_regressions.py tests/test_floor_page.py`. Expected: pass.
- [ ] **Step 5: Commit** `Rewind: finish rolls and hold archiving for them`.

### Task 6: Page logic

**Files:** Create `static/rewind_core.js`, `tests/rewind_core_test.js`, `tests/test_rewind_core.py` (runs Node the way `tests/test_floor_scan.py` does).

**Interfaces, produces** (globals in the browser, `module.exports` in Node):
- `verdict(result, pinned) -> {tone, title, detail, canMark, open}`: `result` is the lookup reply, or `null` when offline; `pinned` is `{job, roll}`; `tone` is `good`, `bad`, `warn` or `unknown`; `open` is `{job, roll}` or `null`.
- `createCollector({burstMs = 400, cooldownMs = 1500}) -> {push(text, now), due(now)}`, with the same results as the floor page's collector. `push` also accepts one text holding several tags on separate lines.
- `createRange() -> {start(scan), step(scan), cancel(), state}`; `step` returns `{from, to, count}` for a scan on the pinned roll, else `null` with the range still open.
- `createOutbox({load, save, post, dbId, onChange}) -> {add(mark), flush(), items(), dismiss(uid), waiting()}`: each item is `{uid, db_id, job_id, body, state: "waiting" | "refused", error}`; `post(item)` resolves to `{status, data}` and rejects when there is no connection. The Android app will supply its own `load` and `save`.

- [ ] **Step 1: Write failing tests**
  - Verdicts: pinned roll is `good`, with FIRST or LAST; another roll of the job is `bad`, "Label 40 is from roll 4", with `open` set; `other_job`, `wrong_product`, `not_issued`, `invalid`, `tid` and `ambiguous` are `bad`; a GO2 tag of this job is `warn`, "Right job. A GO2 tag doesn't say which roll"; `null` is `unknown`, "Not checked", and never `good`.
  - Collector: two tags in one text, or 100 ms apart, give `many`; the same tag twice gives `one`; a held trigger is ignored for 1.5 s.
  - Range: works in either order; a wrong scan keeps it open; cancel clears it.
  - Outbox: a rejected `post` keeps the item waiting; the next `flush` resends the same `uid`; 200 removes it; 400 and 409 make it `refused` with the server's text; 500 keeps it waiting; two `flush()` calls at once post each item once; an item with another `db_id` is not sent; `dismiss` on an item being sent waits for its reply and reports whether the server now has it, and a dismissed item is never posted again; a 409 with `dropped: true` (the mark was removed, or its roll was reset) is `refused` like any other and is never retried; an item keeps the operator in its body after the name changes; a `save` that throws makes `add` throw and leaves `items()` unchanged.
- [ ] **Step 2:** Run `node --test tests/rewind_core_test.js`. Expected: fail, file not found.
- [ ] **Step 3: Implement** the four functions, with no page or network access inside them.
- [ ] **Step 4:** Run it, then `tests/test_rewind_core.py`. Expected: pass, and pytest reports it as passed, not skipped.
- [ ] **Step 5: Commit** `Rewind page: add scan and outbox logic`.

### Task 7: Rewind screens

**Files:** Modify `templates/rewind.html`. Test `tests/test_rewind_page.py` (new).

**Interfaces**
- Consumes: Task 6 functions and the routes from Tasks 1, 2 and 5.
- Produces: `window.jmScan({text, source})`, where `source` is `rfid`, `barcode` or `typed`. It is the one entry point for scans; the scan box and job search call it too. Device storage keys: `jm_rewind_operator`, `jm_rewind_roll`, `jm_rewind_outbox`.

- [ ] **Step 1: Write failing tests:** `GET /rewind` loads `/static/rewind_core.js` with the app version in the address, and contains `window.jmScan`. Run; expected: fail.
- [ ] **Step 2: Name.** Name buttons open on the first **Rewind this roll**, remembered on the device, shown in the header, tap to change. With no names: "No rewinder names are set up. Add them in Settings, Tablets and handhelds."
- [ ] **Step 3: Rewinding.** **Rewind this roll** fixes the roll and survives a reload. Show the spec's screen, coloured by `verdict`, always with words as well as colour. Leave returns to today's behaviour. A slow reply never replaces a newer scan. The burst rule applies only while rewinding. A ticket scanned while rewinding gives "That's a job ticket. Leave this roll to open it."
- [ ] **Step 4: Marks.** Mark bad, Range from with "Mark labels 310 to 318 (9 labels)", reason chips, and a list with x to remove. Each tap makes one `uid`, and the button stays disabled until the next scan. Each mark sends the `resets` number the page last saw for that roll. Every mark goes through the outbox. Waiting marks say "Not sent yet"; refused ones are red with a Dismiss button. Offline, Mark bad uses the raw EPC, and Range from, Send and Finish are disabled with the reason. Send and Finish also stay disabled until `waiting()` is 0. Removing a mark that is still waiting takes it out of the outbox; if it is being sent at that moment, wait for the reply, then delete it on the server. Hide marking where `can_mark` is false.
- [ ] **Step 5: Finish and Send.** **Finish and send** (Finish first, then Send; if Send fails, the roll stays finished and the draft stays) or **Finish, send later** when the draft has marks, otherwise **Finish roll**. Finish and Undo send `operator`. Answer `not_done` with "Encoding hasn't marked this roll done. Finish anyway?" The job screen gets **Send reprint request (N labels)**, a Rewound label on rolls and Undo. Disable buttons while a request is in flight.
- [ ] **Step 6: Check in the sandbox** with `python mock_demo/run_mock.py` and the browser pane, at 360x640, 320x533 and 800x1280: every row of the spec's scan table; mark one label and a range; double tap Mark bad, Send and Finish; go offline, mark, reload after reconnecting, and see one mark saved; looking up tags without rewinding; `/floor` unchanged; no console errors.
- [ ] **Step 7:** Run `tests/test_rewind_page.py tests/test_floor_page.py tests/test_lookup_nonupc.py`. Expected: pass.
- [ ] **Step 8: Commit** `Rewind page: check, mark and finish rolls`.

### Task 8: Desktop screens

**Files:** Modify `app.py` (`/api/jobs`, `/api/jobs/<id>`, `/api/floor`), `templates/index.html`. Test `tests/test_reprints.py`.

**Interfaces**
- Consumes: `reprints.view`, the printed and retry routes, `rewound_*` and `bad_labels`.
- Produces: `reprints_waiting` (requests that are `building`, `ready` or `failed`) on every job in `/api/jobs` and `/api/floor`; `reprints` on `/api/jobs/<id>`.

- [ ] **Step 1: Write a failing test,** `test_waiting_count`: drafts count 0, a `building`, a `ready` and a `failed` request count 3, `printed` and `cancelled` count 0, in both lists. Run; expected: fail.
- [ ] **Step 2: Implement the counts** as one SQL subquery per list. Run; expected: pass.
- [ ] **Step 3: Screens.** "2 reprints waiting" in the jobs table and Roll tracking list. A **Reprints** section in the job pane and Roll tracking panel, drawn by one shared function: number, rolls, labels, reasons, who and when, file names with **Copy path** each, **Open folder** (existing job folder button), **Mark printed** (through `askName`) and **Retry** with the reason. Drafts read "Dana collecting: 4 labels" with no buttons. Rolls show "Rewound" with name, time, bad-label count and Undo.
- [ ] **Step 4: Check in the sandbox** at desktop and 820px width: send from `/rewind` in one tab and see it appear on the desktop without a reload; Copy path; Mark printed; a failed build and Retry; no console errors.
- [ ] **Step 5: Commit** `Jobs: show reprints and rewound rolls`.

### Task 9: Sandbox, Help and final check

**Files:** Modify `mock_demo/run_mock.py`, `mock_demo/seed_demo.py`, `help/app/guide.md`, `help/app/jm.md`, `README.md`, `CHANGELOG.md`, `.claude/skills/encoding-floor-sandbox/SKILL.md`.

- [ ] **Step 1: Sandbox.** Seed rewinders Dana and Lee, one sent request, one draft and one rewound roll, through the app's API. `run_mock.py --lan` writes `host = 0.0.0.0` and prints the address for devices; without it the host stays `127.0.0.1`.
- [ ] **Step 2: Docs.** Help: how to rewind a roll and mark labels, how to print a reprint, and what "Not checked" and "Not sent yet" mean. README: the rewind page is no longer read-only. Sandbox skill: add the Task 7 checks. CHANGELOG under Unreleased: Added lines for marking and reprints, finishing rolls and rewinder names; Changed lines for completed jobs waiting up to 7 days for rewinding, or longer while a reprint is unprinted, and for the question before resetting a roll with marked labels.
- [ ] **Step 3:** Run `python mock_demo/run_mock.py --reset` and confirm the seeded items show on `/rewind` and the desktop.
- [ ] **Step 4:** Run the full suite with Node on PATH. Expected: no failures, and no Node tests skipped.
- [ ] **Step 5: Commit** `Rewind: add demo data, help and changelog`.

### Task 10: Restore keeps rewind work

Run this after Task 5 and before Task 6.

**Files:** Modify `restore_backup.py`. Test `tests/test_restore.py`.

**Interfaces**
- Consumes: Task 1 tables and columns, statuses from Tasks 2 and 4.
- Produces: no new names for later tasks.

- [ ] **Step 1: Write failing tests**
  - `test_rewind_work_counts_as_new_work`: after a backup, only finishing a roll, only adding a mark, only sending a request or only marking one printed each make the plan list that job as changed.
  - `test_keep_new_work_keeps_reprints`: with "keep new work", a job made since the backup and a job changed since it both keep their drafts, requests, items (same `uid`), numbers, statuses, `rewound_at`, `resets` and removed-mark records (`reprint_dropped`). No request is doubled.
  - `test_drop_new_work_drops_reprints`: with "drop new work" the backup's requests are back exactly.
  - `test_db_id_kept`: restoring a version 12 backup over a readable database keeps that database's `db_id`; with no readable current database a new one is made.
  - Extend Task 1's version 12 restore test: after `init_db()`, `user_version` is 13 and `db_id` is unchanged by that start.
- [ ] **Step 2:** Run `tests/test_restore.py`. Expected: the new tests fail.
- [ ] **Step 3: Implement** by extending the existing job snapshot and copy functions, giving copied requests and items new row IDs when needed so they never clash.
- [ ] **Step 4:** Run `tests/test_restore.py tests/test_restore_proofs.py tests/test_reprints.py`. Expected: pass.
- [ ] **Step 5: Commit** `Restore: keep reprint marks and rewound rolls`.

Not covered here: a real scanner, a real tablet and live data. Say so in the pull request.
