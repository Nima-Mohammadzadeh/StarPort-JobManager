# Jobs screen layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On the Jobs screen, only search and Status stay out front. Group by, row density and collapse-all move into one **View** menu, and Priority and Recent activity share the side column as two tabs.

**Architecture:** All changes are in `templates/index.html`.
- **View menu:** the three existing controls move, with their ids unchanged (`group-by`, `density-seg`, `grp-toggle-all`), into `<details class="jm-more view-menu" id="view-menu">`, so `renderJobs` keeps working untouched.
- **Side column tabs:** the `.side` column gets a tab row. A pure `jsSideTab(saved)` picks the tab from the saved preference, and Node tests it like `tests/job_pane_test.js`.
- **Screenshots:** before and after shots plus checks come from a Playwright script in the sandbox, like the job pane change.

**Tech Stack:** Flask/Jinja template, vanilla JS, Node `node:test`, pytest, Playwright (pre-installed).

**Spec:** `docs/superpowers/specs/2026-12-18-ui-layout-refactor-design.md`, section 2.

## Global Constraints

- Out front, in this order: `Jobs` heading, search, `Status` select, then `View` at the right end of the bar.
- The View menu holds three labelled rows: **Group by** (the existing select), **Rows** (the existing density buttons) and **Groups** (the existing collapse/expand-all button, hidden when Group by is None, as today).
- The View summary reads `View ▾`, with `aria-label="View options"`. The menu is anchored right, so it stays on screen.
- The menu closes on Esc (an open dialog closes first, as in the job pane), on a click outside it, and when the job pane opens. Changing a control inside it does not close it.
- Choices are remembered exactly as today (`jm_group`, `jm_density`, `jm_collapsed`).
- Side column tabs, in this order: **Priority** (with its count) and **Activity**. They use `role="tablist"`/`role="tab"` with `aria-selected`. The last chosen tab is saved as `jm_sidetab` and defaults to `priority`.
- The Priority tab keeps the add-ticket box. The Activity tab keeps its Main/Notes/Rolls/All filter. The "Priority" and "Recent activity" headings are replaced by the tabs.
- **Spec change:** the job pane is not altered by this plan. See Ruling 1.
- Templates are rendered by Jinja: never write `${{` inside a JS template literal.
- Add one CHANGELOG line under `## [Unreleased]` → `### Changed`. Do not bump the version.
- Test only in the sandbox (`python mock_demo/run_mock.py --reset`, port 5051).
- Screenshots: desktop 1920x1080 and tablet 820x1180.

**Ruling 1 (needs the user's OK):** the spec says "when the job pane opens, it covers the side column, not the table". The pane today deliberately floats over the whole page with a dim backdrop and is 640px wide at 1920. The side column is 330px. Making the pane cover only the side column would mean redesigning the pane, which is not part of this change. **This plan leaves the pane as it is.**

## Review Focus

- **Esc inside the View menu** closes the menu, not an open job pane or dialog behind it. The Task 1 check "esc closes view menu" covers this.
- **Group by None:** the Groups row hides. Choosing None and then Customer brings it back. The Task 1 check "groups row follows group by" covers this.
- **Saved tab survives a reload**, and a bad saved value falls back to Priority. A Task 1 node test and the "tab remembered" check cover this.
- **Narrow width (820):** the side column drops below the table (existing `@container` rule). The tabs still work there, with no horizontal scroll. The "tablet" check covers this.
- **Keyboard:** with focus on a tab, Left and Right arrows move between Priority and Activity. The "arrow keys switch tabs" check covers this.

---

### Task 0: Before screenshots

**Files:**
- Create: `docs/superpowers/screenshots/jobs-screen/shoot.js`
- Create: `docs/superpowers/screenshots/jobs-screen/before-*.png`

- [ ] **Step 1: Write `shoot.js <prefix>`** in the style of `docs/superpowers/screenshots/job-pane/shoot.js`: light theme, `jm_operator=Sam`, and `localStorage.clear()` before setting those, so saved view choices don't leak between runs. Shots, with no job open:
  - `1-jobs` at 1920x1080, with grouping by customer and compact rows.
  - `2-view-menu` at 1920x1080. Before the change, this is the same as shot 1. After, the View menu is open.
  - `3-activity` at 1920x1080. Before, this scrolls the feed into view. After, the Activity tab is selected.
  - `4-dark` at 1920x1080.
  - `5-tablet` at 820x1180, full page.
  - Checks run only for `after`. Page errors are printed, and the script exits non-zero on a FAIL or any error.
- [ ] **Step 2: Start the sandbox** with `python mock_demo/run_mock.py --reset` in the background and wait for port 5051.
- [ ] **Step 3: Run `node docs/superpowers/screenshots/jobs-screen/shoot.js before`.** Expected: five PNGs and no errors.
- [ ] **Step 4: Commit** with the message "Jobs screen: before screenshots".

### Task 1: View menu and side tabs

**Files:**
- Modify: `templates/index.html` (the Jobs bar around line 1248, the `.side` column around line 1275, CSS near lines 337 and 540, the Escape handler, the document click listener)
- Create: `tests/jobs_screen_test.js`
- Modify: `tests/test_roll_tracker.py` (add `test_jobs_screen_node_tests`, the same as the job pane one)
- Modify: `CHANGELOG.md`
- Modify: `docs/superpowers/screenshots/jobs-screen/shoot.js` (checks)

**Interfaces:**
- Produces: `jsSideTab(saved) -> 'priority' | 'activity'`, between `/* jobs-screen-logic:start */` and `/* jobs-screen-logic:end */`. Also `setSideTab(name)` (page-only: it toggles the panels and `aria-selected`, then saves `jm_sidetab`).

- [ ] **Step 1: Write failing node tests in `tests/jobs_screen_test.js`.**
  - `jsSideTab('activity') === 'activity'` and `jsSideTab('priority') === 'priority'`.
  - `jsSideTab(null) === 'priority'`, `jsSideTab('') === 'priority'` and `jsSideTab('bogus') === 'priority'`.
- [ ] **Step 2: Add the after-only checks to `shoot.js`.**
  - `bar controls`: the visible direct controls in `#v-jobs .bar` are the search, `#status-sel` and `#view-menu summary`. `#group-by` is not visible until View is opened.
  - `view menu opens`: `#view-menu` opens on a click, and `#group-by`, `#density-seg` and `#grp-toggle-all` are visible inside it.
  - `change keeps menu open`: `selectOption('#group-by','status')` leaves `#view-menu` open, and the table class contains `g-status`.
  - `groups row follows group by`: choosing `none` hides `#grp-toggle-all`, and choosing `customer` shows it again.
  - `esc closes view menu`: Escape closes `#view-menu`.
  - `click outside closes`: a click on the `h1` closes it.
  - `tabs`: the `#side-tabs [role=tab]` texts start with `['Priority','Activity']`. Clicking Activity shows `#feed-list`, hides `#pc-list` and sets `aria-selected` on Activity.
  - `tab remembered`: after a reload, Activity is still selected.
  - `arrow keys switch tabs`: focus the Activity tab and press ArrowLeft, and Priority is selected.
  - `tablet`: at 820, `document.documentElement.scrollWidth <= innerWidth` and both tabs are visible.
- [ ] **Step 3: Run `node --test tests/jobs_screen_test.js`.** Expected: FAIL with "jobs-screen-logic markers not found". Then restart the sandbox and run `node .../jobs-screen/shoot.js after`. Expected: FAIL on the new checks. Delete the `after-*.png` files this run writes.
- [ ] **Step 4: Implement `jsSideTab` between the markers.** Run the node tests. Expected: PASS.
- [ ] **Step 5: Build the View menu.**
  - Replace `.bar-right`'s contents with `<details class="jm-more view-menu" id="view-menu"><summary class="btn sm" aria-label="View options">View ▾</summary><div class="menu">…</div></details>`. The menu holds the three existing controls, each in a labelled row.
  - Keep `margin-left:auto` on `.bar-right` so View sits at the right end.
  - Add the view menu to the Escape handler: `.ov.on` first, then `#jm-more`, then `#view-menu`, then the pane.
  - Extend the document click listener so a click outside `#view-menu` closes it.
  - `openJob` closes `#view-menu`.
- [ ] **Step 6: Build the side tabs.**
  - Put `<div class="side-tabs stabs" id="side-tabs" role="tablist" aria-label="Side panel">` with the two tab buttons at the top of `.side`. Priority shows `#pc-count` inside its tab.
  - Mark the `.pcard` and `.feed` as `role="tabpanel"`, and show only the selected one.
  - Remove the two `h2` headings. Keep the `pc-add` input row and `#feed-seg`.
  - The selected panel fills the column height (`flex:1`).
  - Arrow keys move between the tabs.
  - On load, call `setSideTab(jsSideTab(pref('sidetab', '')))`.
- [ ] **Step 7: Add the CHANGELOG line** under Unreleased → Changed: "Jobs screen: Group by, row density and collapse-all moved into one View menu; Priority and Recent activity share the side column as tabs."
- [ ] **Step 8: Restart the sandbox, then run `node .../jobs-screen/shoot.js after`.** Expected: every check passes and there are no errors. Then run the full suite: `python -m pytest -q -o tmp_path_retention_policy=none --basetemp=<scratchpad>/pt`. Expected: all pass.
- [ ] **Step 9: Look at each before/after pair.** Confirm the jobs and data match and that nothing else on the screen moved. Stop the sandbox process you started.
- [ ] **Step 10: Commit** with the message "Jobs screen: View menu and Priority/Activity tabs", including the `after-*.png` files.
