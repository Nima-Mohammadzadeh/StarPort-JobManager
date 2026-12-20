# Needs Attention List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a panel at the top of the Jobs screen that lists six kinds of slipped work, each with one button that fixes
it and a shared Later.

**Architecture:** a new module, `attention.py`, works out the lines from the database each time
`GET /api/attention` is called. A new table, `attention_hidden`, holds the Later choices. The Jobs page renders the
panel and refreshes it with the job list. A new column, `jobs.proof_status`, records the proof result when a job is
made.

**Tech Stack:** Python 3 and Flask, SQLite with versioned migrations (`migrations.py`), vanilla JS in
`templates/index.html`, pytest, and `node --test` for page logic.

**Spec:** `docs/superpowers/specs/2026-12-20-needs-attention-design.md`

## Global Constraints

- **Open jobs only:** status Pending, In Progress or On Hold, and `archived_at IS NULL`.
- **"Today":** the host PC's local date, from `datetime.now()`. Never use UTC.
- **Thresholds are constants at the top of `attention.py`:** `HOLD_DAYS = 2`, `CAP = 8` (CAP lives in the JS). The
  overnight boundary is local midnight.
- **Kind order:** `running`, `complete`, `hold`, `due`, `proof`, `late`. Inside a kind, sort by due date (none last),
  then by ticket.
- **Keys:** `f"{kind}:{job_id}"`, or `"late"`.
- **Later modes:** `tomorrow` (until the next local midnight), `3days` (now + 3 days), `change` (until the facts
  differ).
- **Due dates come in two forms:** `YYYY-MM-DD…` or `M/D/YY` (or `M/D/YYYY`, or with dots). Parse both the way
  `dueIso()` does in `templates/index.html:2103`. A date that can't be parsed is ignored, never an error.
- **Database changes:** only a new migration step `(5, ...)` appended to `MIGRATIONS`. Never edit a shipped step.
- **Wording:** plain text in sentence case, matching the spec's sentences.
- **Changelog:** one line under `## [Unreleased]` → `### Added` in `CHANGELOG.md`. No version bump.
- **Commits:** subject `Area: imperative summary` of 60 characters or fewer. Work on branch `claude/nifty-tesla-aulnfd`.

## Review Focus

- **A due date typed as `12/21/26`** must count for Due soon and Late exactly like `2026-12-21`. Task 3 has
  `test_due_dates_in_both_formats`.
- **A job with no rolls** (a Special job without data) must never show as Ready to complete or Left running. It can
  show as Due soon. Task 3 has `test_job_without_rolls`.
- **A job moved off hold and back on hold** dates its hold from the latest "set to On Hold" entry, so an old note
  doesn't count. Task 3 has `test_hold_counts_from_latest_hold`.
- **Hiding a line that has since cleared** (for example, the job was completed on another PC) must answer 404 and
  change nothing. Task 4 has `test_hide_unknown_key_is_404`.
- **The panel crossing midnight while open** must show the new overnight and due lines within 5 minutes, without
  any data change. Task 5's browser check advances the clock, and Task 5 adds the 5-minute refresh.

---

### Task 1: Migration step 5 (proof status and hidden lines)

**Files:**
- Modify: `migrations.py`: add `_v5_attention`, and append `(5, "needs attention: proof result on jobs, hidden lines", _v5_attention)` to `MIGRATIONS`.
- Test: `tests/test_attention.py` (new).
- Modify: `tests/conftest.py`: add `"attention"` to `APP_MODULES`, after `"rollprint"`.

**Interfaces:**
- Produces: column `jobs.proof_status TEXT` (NULL, `found`, `missing` or `added`).
- Produces: table `attention_hidden(key TEXT PRIMARY KEY, until TEXT, facts TEXT, hidden_by TEXT, hidden_at TEXT NOT NULL)`.
  Times are `now_str()` format, `%Y-%m-%d %H:%M:%S`.

- [ ] **Step 1: Write the failing test**

```python
def test_migration_adds_proof_status_and_hidden_table(jm):
    conn = jm.app.get_db()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
    assert "proof_status" in cols
    hcols = [r[1] for r in conn.execute("PRAGMA table_info(attention_hidden)")]
    assert hcols == ["key", "until", "facts", "hidden_by", "hidden_at"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 5
```

- [ ] **Step 2:** Run `python3 -m pytest tests/test_attention.py -q`. Expected: FAIL, because `proof_status` is missing.
- [ ] **Step 3:** Implement `_v5_attention(conn)` with `_add_col` and `CREATE TABLE IF NOT EXISTS`.
- [ ] **Step 4:** Run `python3 -m pytest tests/test_attention.py tests/test_migrations.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit: `Database: add proof status and hidden attention lines`.

### Task 2: Record the proof result

**Files:**
- Modify: `app.py`:
  - `_save_new_job` (around line 661): add `proof_status=?` to the UPDATE, and log the missing result.
  - The upload route (around line 2075): when `sub == "Proof"` and files were saved, `UPDATE jobs SET proof_status='added' WHERE id=? AND proof_status='missing'`.
- Test: `tests/test_proofs.py`, which reuses its `lib` fixture and the `_job`, `_pdf`, `_registry` and `_row` helpers.

**Interfaces:**
- Consumes: `s.proof` from `_copy_proof`, which is `None` for Special jobs or jobs with no UPC, and otherwise `{"found", "file", "warnings", ...}`.
- Produces: `jobs.proof_status`:
  - `found` when `s.proof["found"] and s.proof["file"]`;
  - `missing` when `s.proof` is set otherwise;
  - NULL when `s.proof is None`.
- Produces: when missing, one activity row with kind `proof_missing` and message `"{label}: no proof found — {warnings joined by '; '}"`, using `s.created_by`.

- [ ] **Step 1: Write the failing tests** in `tests/test_proofs.py`:
  - `test_proof_status_found`: the registry row and the PDF exist. Assert `proof_status == "found"`.
  - `test_proof_status_missing_and_logged`: the registry has no row for the UPC. Assert `"missing"`, and exactly
    one `proof_missing` activity row for the job.
  - `test_special_job_has_no_proof_status`: `create_job({... "job_type": "special" ...})` with no UPC. Assert
    `proof_status is None`.
  - `test_upload_to_proof_marks_added`: on a missing job, POST a file to the job's upload route with folder
    `Proof`. Assert `"added"`. Then upload to `Print` on another missing job, and assert it stays `"missing"`.
- [ ] **Step 2:** Run `python3 -m pytest tests/test_proofs.py -q`. Expected: the 4 new tests FAIL.
- [ ] **Step 3:** Implement as described in Interfaces.
- [ ] **Step 4:** Run `python3 -m pytest tests/test_proofs.py tests/test_job_build.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit: `New job: record whether a proof was found`.

### Task 3: The six rules (`attention.py`)

**Files:**
- Create: `attention.py`.
- Test: `tests/test_attention.py`.

**Interfaces:**
- Produces: `due_iso(s: str | None) -> str | None`, the Python twin of `dueIso()`.
- Produces: `items(conn, now: datetime) -> list[dict]`, sorted per Global Constraints. Each dict has:
  `key, kind, job_id (int|None), ticket, customer, text, detail, action, facts, due (iso|None), folder_path`.
  - `action` is one of: `{"type": "roll", "roll": int}`, `{"type": "complete"}`, `{"type": "note"}`,
    `{"type": "priority"}`, `{"type": "open"}`, `{"type": "folder"}`, `{"type": "late"}`.
  - `facts` is a JSON string (`json.dumps(..., sort_keys=True)`), used by Later's `change` mode.
  - `ticket` is `job_ticket`, or `job_number` when the ticket is empty.
- **Rules** (sentences exactly as in the spec):
  - `running`:
    - **When:** rolls with status `running`/`paused` and `started_at < f"{today} 00:00:00"`. One item per job.
    - **Sentence:** "Roll 4 has been in progress since yesterday 16:40", or "Rolls 4 and 5 have been …" using the earliest `started_at`.
    - **Time words:** "today HH:MM", "yesterday HH:MM", else "MM/DD HH:MM".
    - **Detail:** `customer · started_by · printer` of the lowest roll, skipping empty parts.
    - **Action:** `roll` with the lowest roll number.
    - **Facts:** `[[n, status, started_at], ...]`.
  - `complete`:
    - **When:** the job has at least 1 roll and every roll is `complete` or `verified`.
    - **Sentence:** "All {n} rolls are done but the job is still {status}" ("All 1 roll is done …" when n == 1).
    - **Detail:** `customer · last roll finished MM/DD HH:MM`.
    - **Facts:** `[status, n]`.
  - `hold`:
    - **When:** status On Hold. `held_at` is the max `activity.ts` where `job_id=? AND kind='status' AND message LIKE '%set to On Hold'`, else `jobs.updated_at`. The job shows when `now - held_at > timedelta(days=HOLD_DAYS)` and there is no `job_notes` row with `created_at >= held_at`.
    - **Sentence:** "On hold for {days} days with no note saying why".
    - **Detail:** `customer · held by {actor} MM/DD`, with the actor from that activity row, left out if none.
    - **Facts:** `[held_at]`.
  - `due`:
    - **When:** status Pending or In Progress, `due_iso(due_date)` in `{today, next_working_day(today)}`, and no roll with a status other than `pending`.
    - **Next working day:** today + 1, skipping Saturday and Sunday.
    - **Sentence:** "Due today and no roll has started", "Due tomorrow and …", or "Due Monday and …" when the next working day isn't tomorrow.
    - **Detail:** `customer · {n} rolls · not in the Priority list` or `· #{rank} in Priority`.
    - **Action:** `priority` when `priority_rank` is NULL, else `open`.
    - **Facts:** `[due, rank]`.
  - `proof`:
    - **When:** `proof_status = 'missing'`.
    - **Sentence:** "No approved proof was found when the job was made".
    - **Detail:** `customer`.
    - **Action:** `folder`.
    - **Facts:** `["missing"]`.
  - `late`:
    - **When:** at least one open job has `due_iso < today`. One item.
    - **Key:** `"late"`, with `job_id`, `ticket` and `customer` set to None.
    - **Sentence:** "{n} jobs are past their due date" ("1 job is …").
    - **Detail:** `Oldest: {ticket}, {days} days`.
    - **Action:** `late`.
    - **Facts:** `[n, oldest job id]`.

- [ ] **Step 1: Write the failing tests.** Add a helper `_job_with_rolls(jm, n, statuses, **cols)` that makes a job
  through `jm.job()`, then sets the roll statuses and timestamps and the job columns directly with SQL. Use a fixed
  `NOW = datetime(2026, 12, 18, 9, 0)`, which is a Friday.
  - `test_running_overnight_shows_and_today_does_not`: started 2026-12-17 16:40 → one item, text "Roll 2 has been in progress since yesterday 16:40". Started 2026-12-18 07:00 → no item.
  - `test_running_groups_rolls_per_job`: rolls 4 and 5 left running → one item, "Rolls 4 and 5 …".
  - `test_complete_counts_verified`: rolls `complete` and `verified`, status In Progress → item, action `complete`. Status Complete → none.
  - `test_job_without_rolls`: a job with no `job_rolls` rows and due today → no `running`/`complete` item, but a `due` item.
  - `test_hold_threshold_and_note`: held 2026-12-15 → item, "On hold for 3 days with no note saying why". A note dated 2026-12-16 → none. Held 2026-12-17 → none.
  - `test_hold_counts_from_latest_hold`: held 12/01, note 12/02, back to In Progress, held again 12/14 with no later note → item.
  - `test_due_friday_includes_monday`: due 2026-12-21 (Monday), all rolls pending → item "Due Monday and no roll has started". Due 2026-12-22 → none. One roll running → none.
  - `test_due_action_depends_on_priority`: `priority_rank` NULL → `priority`; rank 2 → `open`.
  - `test_due_dates_in_both_formats`: `12/21/26` gives the same `due` item as `2026-12-21`. `12/01/26` counts as late. A garbage string gives no `due` or `late` item and no error.
  - `test_proof_missing_only`: `proof_status` `missing` → item; `added`, `found` and NULL → none.
  - `test_late_single_line`: three open jobs past due and one Complete past due → one `late` item, "3 jobs are past their due date", oldest ticket in the detail.
  - `test_closed_and_archived_never_show`: Complete, Cancelled and archived jobs that meet every other rule → `items()` is empty.
  - `test_order`: one of each kind → kinds in the Global Constraints order.
  - `test_due_iso`: `"2026-12-21"`, `"12/21/26"`, `"12/21/2026"`, `"12.21.26"` → `"2026-12-21"`. `"soon"`, `""` and `None` → `None`.
- [ ] **Step 2:** Run `python3 -m pytest tests/test_attention.py -q`. Expected: FAIL, `No module named 'attention'`.
- [ ] **Step 3:** Implement `attention.py`: one private function per rule, `_running(conn, now)` and so on, each
  returning a list of dicts. `items()` concatenates them and sorts.
- [ ] **Step 4:** Run `python3 -m pytest tests/test_attention.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit: `Needs attention: rules for the six lines`.

### Task 4: Later, and the API

**Files:**
- Modify: `attention.py`: add hiding.
- Modify: `app.py`: add `import attention as ATTN`, three routes, and the stamp.
- Test: `tests/test_attention.py`.

**Interfaces:**
- Produces: `split(conn, items: list, now) -> (shown: list, hidden: list)`.
  - A hidden row comes back (its row is deleted) when `until` is set and `until <= now`, or when `until` is NULL
    and `facts` differ from the item's.
  - Rows whose key is not among `items` are deleted.
  - Each hidden item gets `hidden_by` and `until` (None for `change`).
- Produces: `hide(conn, item: dict, mode: str, who: str, now) -> None`. `until` is the next midnight for
  `tomorrow`, `now + timedelta(days=3)` for `3days`, and NULL for `change`. Stores `item["facts"]`. Uses
  INSERT OR REPLACE.
- Produces: `unhide(conn, key: str) -> None`.
- Produces: `GET /api/attention` → `{"items": shown, "hidden": hidden}`, using `datetime.now()`.
- Produces: `POST /api/attention/hide` with `{key, mode, who}`. The server recomputes the items and finds the key.
  - Unknown key → 404 `"That line has already cleared."`
  - Bad mode → 400.
  - Empty `who` → 400 `"Enter your name"`.
  - Success → `{"success": true}`.
- Produces: `POST /api/attention/unhide` with `{key}` → `{"success": true}`.
- Modify: `/api/stamp` gains `(SELECT COUNT(*) || ':' || IFNULL(MAX(hidden_at), '') FROM attention_hidden)` as a
  fifth `|` part, so every PC refreshes when a line is hidden or shown.

- [ ] **Step 1: Write the failing tests**, using `jm.app.app.test_client()` for the routes:
  - `test_hide_tomorrow_comes_back_after_midnight`: `hide(..., "tomorrow", now=NOW)`. `split` at NOW + 1h shows it as hidden. `split` at 2026-12-19 00:00:01 shows it and has deleted the row.
  - `test_hide_3days`: hidden at +2 days 23h, back at +3 days.
  - `test_hide_until_change`: still hidden with the same facts. Once the note count, rolls or due date change → shown.
  - `test_cleared_line_drops_its_hide`: hide a `complete` item, then complete the job → the `attention_hidden` row is gone after `split`.
  - `test_api_hide_and_unhide`: GET has the key in `items`. POST hide with `who="Dana"` → GET has it in `hidden` with `hidden_by == "Dana"`. POST unhide → back in `items`.
  - `test_hide_unknown_key_is_404`: POST hide `{"key": "complete:99999", "mode": "change", "who": "Dana"}` → 404, and the table is empty.
  - `test_hide_needs_name_and_mode`: an empty who → 400, mode `"forever"` → 400.
  - `test_stamp_changes_on_hide`: the stamp before and after a hide differs.
- [ ] **Step 2:** Run `python3 -m pytest tests/test_attention.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement as described in Interfaces.
- [ ] **Step 4:** Run `python3 -m pytest -q`. Expected: everything passes (556 existing tests plus the new ones).
- [ ] **Step 5:** Commit: `Needs attention: Later and the attention API`.

### Task 5: The panel on the Jobs screen

**Files:**
- Modify: `templates/index.html`:
  - CSS near the other Jobs styles.
  - Markup: `<div id="attn" class="attn" hidden></div>` between `#v-jobs > .bar` and `.with-feed`, and
    `<span class="nav-badge" id="attn-count" hidden></span>` inside the Jobs sidebar button (line 1346).
  - JS: see Interfaces.
- Test: `tests/jobs_screen_test.js` (logic). Browser check in the sandbox.

**Interfaces:**
- Consumes: `GET /api/attention` and the hide and unhide routes from Task 4. Existing helpers: `api`, `esc`,
  `toast`, `askName`, `openJob`, `setStatus`, `priorityChange`, `openFolder`, `closeDrawer`, `showView`,
  `openWork`, `openRoll`, `pref` and `setPref`, `localIso`, `dueIso`, `renderJobs`, `STATUS_FILTER`.
- Produces, between the `jobs-screen-logic` markers:
  - `jsAttnVisible(items, showAll, cap = 8) -> {shown, more}`;
  - `jsIsLate(job, today) -> bool`, which is true for an open status with `dueIso(due_date) < today`. `dueIso` has
    to move inside the markers, or be passed in.
- Produces: `FILTERS` gains `['late', 'Late', j => jsIsLate(j, localIso())]` right after `'open'`.
- Produces: `let ATTN = {items: [], hidden: []}`, `async function loadAttention()`, `function renderAttention()`
  and `async function attnAct(key, btn)`.
  - `attnAct` per action type:
    - `roll` → `closeDrawer(); showView('rolls'); await openWork(id); openRoll(n)`;
    - `complete` → `await openJob(id); setStatus('Complete', btn)`;
    - `note` → `await openJob(id); $('#d-note-body').focus()`;
    - `priority` → `priorityChange('add', id)`;
    - `open` → `openJob(id)`;
    - `folder` → `openFolder(id, item.folder_path)`;
    - `late` → `STATUS_FILTER = 'late'; renderJobs()`.
  - Later menu: `attnLater(key, mode)` → `askName('Who is hiding this?', item.text)` → POST hide → `loadAttention()`.
  - `attnShowAgain(key)` → POST unhide → `loadAttention()`.
- **Refresh:**
  - `loadAttention()` is called in `start()` after `loadJobs()`, inside `refreshList()` when Jobs is the visible
    view, and from `setInterval(loadAttention, 300000)`.
  - The fold state uses `pref('attn_folded', '0')`.
  - The badge shows `items.length` and is hidden at 0. The panel is hidden when `items.length === 0 && hidden.length === 0`.
  - With 0 items but some hidden, the panel shows only "Hidden (N)".

- [ ] **Step 1: Write the failing tests** in `tests/jobs_screen_test.js`. Extend the `new Function` return to
  include `jsAttnVisible, jsIsLate`.
  - `jsAttnVisible` with 10 items and `showAll=false` → 8 shown, `more === 2`. With `showAll=true` → 10 shown and `more === 0`.
  - `jsIsLate({status: 'Pending', due_date: '12/01/26'}, '2026-12-18')` → true. With status `Complete` → false. With `due_date` `''` → false.
- [ ] **Step 2:** Run `node --test tests/jobs_screen_test.js`. Expected: FAIL, `jsAttnVisible is not a function`.
- [ ] **Step 3:** Implement the markup, the CSS and the functions.
  - **Look:** match the samples page (first section). There's an amber header strip with the count, rows laid out
    as kind label, sentence with detail, main button, and Later ▾. The Later menu has the three choices plus "The
    line comes back if the job changes again." under "Until something changes".
  - **Theme:** use the existing CSS variables, so the dark theme and the other themes work.
  - **Ticket link:** clicking the ticket text calls `openJob(id)`.
  - **Hidden list:** each hidden row carries a title (hover text) of "Hidden by {hidden_by} until {until as Sat 12/19 00:00}", or "… until something changes" when `until` is null.
  - **Note:** the spec had the page send `facts`. The plan has the server work them out again instead, so a stale page can't save stale facts.
- [ ] **Step 4:** Run `node --test tests/jobs_screen_test.js` and `python3 -m pytest tests/test_roll_tracker.py -q`. Expected: PASS.
- [ ] **Step 5: Browser check in the sandbox.** Use the `encoding-floor-sandbox` skill or
  `python mock_demo/run_mock.py --reset`, then a Playwright script with screenshots at 1455 and 1920 wide, light and
  dark. Confirm:
  - the panel and badge show on the demo data;
  - Fold persists across a reload;
  - each button type does its job: open roll, complete with the name prompt, focused note box, add to Priority,
    the Late filter showing late jobs;
  - Later → name → the line moves under "Hidden (N)" → Show again;
  - there are no console errors.

  Then use `page.clock` to move the time to 00:05 the next day, wait 5 minutes of fake time, and check that a roll
  started the evening before now shows as Left running.
- [ ] **Step 6:** Commit: `Jobs screen: needs attention panel`.

### Task 6: Changelog and full check

**Files:**
- Modify: `CHANGELOG.md`: under `## [Unreleased]`, add `### Added` with:
  `- Jobs: a Needs attention list at the top shows rolls left running overnight, jobs with every roll done but not completed, holds with no note after 2 days, jobs due soon that haven't started, jobs whose proof wasn't found, and how many jobs are late. Each line has one button to deal with it, and Later hides it for everyone until tomorrow, for 3 days, or until something changes. New jobs now record whether their proof was found.`

- [ ] **Step 1:** Edit `CHANGELOG.md` as above.
- [ ] **Step 2:** Run `python3 -m pytest -q` and `node --test tests/*.js`. Expected: all pass, and `tests/test_version.py` still passes, with no version change.
- [ ] **Step 3:** Commit: `Changelog: needs attention list`.
- [ ] **Step 4:** Push: `git push -u origin claude/nifty-tesla-aulnfd`.
