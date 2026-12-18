# Job pane actions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The job pane shows the status button plus Roll tracking, Open folder and Edit out front, and moves every other action into one ⋯ menu.

**Architecture:** A pure function `jpActions(job, rollCount)` decides which actions go where. It sits between `/* job-pane-actions:start */` and `/* job-pane-actions:end */` markers in `templates/index.html`, and Node tests it the way `tests/roll_tracker_test.js` tests the roll tracker. `renderDrawer` builds the `.d-actions` HTML from its result. A Playwright script takes the before and after screenshots in the sandbox.

**Tech Stack:** Flask/Jinja template, vanilla JS, Node `node:test`, pytest, Playwright (pre-installed).

**Spec:** `docs/superpowers/specs/2026-12-18-ui-layout-refactor-design.md`, section 1. This plan covers only the job pane.

## Global Constraints

- The status button is unchanged: Pending → "Start job", In Progress → "Mark complete", On Hold → "Resume job", Complete → "Reopen job", Cancelled → "Reopen job". Archived jobs have none.
- Out front, in this order: status button, Roll tracking (only when the job has rolls), Open folder (disabled with no `folder_path`), Edit (`aria-label` and `title` "Edit details").
- ⋯ menu, in this order: Put on hold (In Progress and not archived), Print roll sheet (disabled with no rolls), Add data (when `!archived_at && (upc || data_sheet)`), Add to / Remove from priority (not archived), Archive / Move back to jobs, Set status select, separator, Delete job record….
- The ⋯ summary has `aria-label="More actions"` and `title="More actions"`.
- No action does anything different from today. The same handlers are called.
- Templates are rendered by Jinja: never write `${{` inside a JS template literal.
- Add one CHANGELOG line under `## [Unreleased]` → `### Changed`. Do not bump the version.
- Test only in the sandbox (`python mock_demo/run_mock.py`, port 5051), never against the live app.

## Review Focus

- **Esc with the ⋯ menu open** should close only the menu and leave the pane open. Today it closes the whole pane. Task 2 adds a check for this to the screenshot script.
- **Archived job:** no status button, and no Put on hold or priority entry. The menu shows "Move back to jobs". Covered by a Task 1 test.
- **Job with no rolls (Initech 40170, special):** no Roll tracking button, and Print roll sheet is disabled. Covered by a Task 1 test.
- **Tablet width (820px):** the four front buttons and ⋯ fit without horizontal scroll, and the menu stays inside the pane. Covered by a Task 2 screenshot and check.
- **Clicking a menu action** runs it and closes the menu, so the menu doesn't stay open over a dialog. Covered by a Task 2 check.

---

### Task 0: Before screenshots

**Files:**
- Create: `docs/superpowers/screenshots/job-pane/shoot.js`
- Create: `docs/superpowers/screenshots/job-pane/before-*.png`

- [ ] **Step 1: Write `shoot.js <prefix>`.** Based on `screenshots/side-pane/pane_test.js`: viewport 1440x900, light theme, `jm_operator=Sam`, base URL `http://127.0.0.1:5051`. It opens the job with each ticket below by clicking its row in `#jobs-body`, waits for `#job-pane.on`, and writes `<prefix>-<name>.png` in its own folder:
  - `1-in-progress` (40121), `2-more-open` (40121, after clicking `#jm-more summary`), `3-pending` (40161), `4-no-rolls` (40170), `5-dark` (40121, `jm-theme=dark`), `6-tablet` (40121, viewport 820x1180).
  - It prints `PASS`/`FAIL` lines for any checks present (none yet), any page errors, and exits non-zero on a FAIL.
- [ ] **Step 2: Start the sandbox from a clean seed** with `python mock_demo/run_mock.py --reset` in the background and wait for port 5051.
- [ ] **Step 3: Run `node docs/superpowers/screenshots/job-pane/shoot.js before`.** Expected: six `before-*.png` files and no page errors.
- [ ] **Step 4: Commit** `shoot.js` and the `before-*.png` files: "Job pane: before screenshots".

### Task 1: `jpActions` and the new actions row

**Files:**
- Modify: `templates/index.html` (`renderDrawer` `.d-actions` block, around line 2121; CSS near line 885)
- Create: `tests/job_pane_test.js`
- Modify: `tests/test_roll_tracker.py`. Add `test_job_pane_node_tests` running `job_pane_test.js`, the same as the existing roll tracker test.
- Modify: `CHANGELOG.md`

**Interfaces:**
- Produces: `jpActions(job, rollCount) -> {primary: {label, status} | null, front: string[], menu: string[]}`. `front` and `menu` hold action keys from this set: `roll_tracking`, `open_folder`, `edit`, `hold`, `roll_sheet`, `add_data`, `priority_add`, `priority_remove`, `archive`, `unarchive`, `set_status`, `delete`. `job` uses the fields `status`, `archived_at`, `upc`, `data_sheet`, `priority_rank` and `folder_path`. Disabled state (no folder, no rolls) is decided by the renderer, not by this function.

- [ ] **Step 1: Write failing tests in `tests/job_pane_test.js`.** Extract the code between the markers as `roll_tracker_test.js` does.
  - `in progress with rolls`: `jpActions({status:'In Progress', upc:'0123', folder_path:'x'}, 10)` deep-equals `{primary:{label:'Mark complete', status:'Complete'}, front:['roll_tracking','open_folder','edit'], menu:['hold','roll_sheet','add_data','priority_add','archive','set_status','delete']}`.
  - `no rolls`: `front` is `['open_folder','edit']` for `({status:'Pending'}, 0)`, `primary.label` is `'Start job'`, and `menu` has no `hold`.
  - `archived`: `({status:'Complete', archived_at:'2026-12-01', upc:'1'}, 3)` has `primary === null`, and `menu` deep-equals `['roll_sheet','unarchive','set_status','delete']`.
  - `in priority`: `priority_rank: 2` puts `priority_remove` in the menu, not `priority_add`.
  - `each status label`: On Hold → "Resume job"/In Progress, Complete → "Reopen job"/In Progress, Cancelled → "Reopen job"/Pending.
  - `special job with data sheet`: `{status:'Pending', data_sheet:'go2'}` includes `add_data`. With neither `upc` nor `data_sheet` it does not.
- [ ] **Step 2: Run `node --test tests/job_pane_test.js`.** Expected: FAIL with "job-pane-actions markers not found".
- [ ] **Step 3: Implement `jpActions` between the markers** in `templates/index.html`, just above `renderDrawer`. Move the existing `next` status map into it.
- [ ] **Step 4: Run `node --test tests/job_pane_test.js`.** Expected: all pass.
- [ ] **Step 5: Rewrite the `.d-actions` block in `renderDrawer`** from `jpActions(j, rolls.length)`, using one key → HTML map that reuses today's handlers (`setStatus`, `trackJob`, `openFolder`, roll-sheet `window.open`, `openEdit`, `openAddData`, `priorityChange`, `archiveJob`, `deleteJob`). The ⋯ summary label is `⋯` with `aria-label`/`title` "More actions". The menu uses the existing `.jm-more .menu` styles. Delete stays `btn sm danger` after a `.sep`.
- [ ] **Step 6: Fix Esc and close-on-pick.** In the Escape handler (around line 2297), if `#jm-more` is open, close it, return focus to its summary, and stop. Clicking any `.menu .btn` inside `#jm-more` sets `open = false` before its handler runs its dialog.
- [ ] **Step 7: Add the CHANGELOG line** under Unreleased → Changed: "Job pane: status button plus Roll tracking, Open folder and Edit out front; everything else moved into the ⋯ menu. Esc closes the menu without closing the job."
- [ ] **Step 8: Run `python -m pytest -q -o tmp_path_retention_policy=none --basetemp=<scratchpad>/pt`.** Expected: all pass, including `test_job_pane_node_tests` and `test_version.py`.
- [ ] **Step 9: Commit**: "Job pane: three daily actions out front, the rest in a ⋯ menu".

### Task 2: After screenshots and sandbox checks

**Files:**
- Modify: `docs/superpowers/screenshots/job-pane/shoot.js`
- Create: `docs/superpowers/screenshots/job-pane/after-*.png`

- [ ] **Step 1: Add checks to `shoot.js`.** They run on every pass and only report on the before run. Each prints PASS or FAIL:
  - `front buttons`: the visible `.d-actions > .btn` texts for 40121 equal `['Mark complete','Roll tracking','Open folder','Edit']`.
  - `esc closes menu only`: open ⋯, press Escape, then `#jm-more` is not open and `#job-pane.on` still exists.
  - `pick closes menu`: open ⋯, click "Add to priority", then `#jm-more` is not open. Undo with "Remove from priority".
  - `no rolls`: on 40170 there is no "Roll tracking" button.
  - `tablet fit`: at 820 wide, `document.documentElement.scrollWidth <= innerWidth`, and the open menu's right edge is at most the pane's right edge.
- [ ] **Step 2: Restart the sandbox** (`python mock_demo/run_mock.py --reset`) so it copies the new template.
- [ ] **Step 3: Run `node docs/superpowers/screenshots/job-pane/shoot.js after`.** Expected: six `after-*.png` files, every check PASS, and no page errors.
- [ ] **Step 4: Look at each before/after pair.** Confirm the same job is shown in each pair and nothing else on the pane moved.
- [ ] **Step 5: Stop the sandbox process you started, by its id. Then commit** the script and the `after-*.png` files: "Job pane: after screenshots", and push the branch.
