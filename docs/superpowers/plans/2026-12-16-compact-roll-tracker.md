# Compact Roll Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Roll tracking page layout with the compact roll tracker mock: compact job list, one-line
header, a roll table with per-row Printer / Name / Start-Complete, and a hideable roll panel on the right.

**Architecture:** Front end only. Rewrite the roll tracking render functions and CSS in `templates/index.html`
(`renderFloor`, `renderWork`, `rollRowHtml`, `rollBatchesHtml`, `rollPanelHtml`, `rollAction`) and reuse
the existing endpoints: `POST /api/jobs/<id>/rolls/<n>/printer` (start / move / take off),
`POST /api/jobs/<id>/rolls/<n>` (complete, running = pause/reopen, pending = reset), `PATCH /api/jobs/<id>`
(job status), `GET /api/floor/config` (encoder names). Pure decision logic sits between markers so Node can test it.

**Tech Stack:** Flask + Jinja template, vanilla JS, Node `node:test` (run through pytest), Playwright for the sandbox check.

**Spec:** `docs/superpowers/specs/2026-12-16-compact-roll-tracker-design.md`

## Global Constraints

- Desktop only (mock is 1440x900). No tablet work, no `/rewind`, no `/floor`.
- No tag check (scan box) and no BarTender copy-path buttons on this page.
- Keep Start job / Hold job / Resume job by status, Open folder, Print roll sheet, Job details.
- No changes to `app.py` or any serial/registry/journal code.
- Never write `${{` inside a JS template literal in `templates/index.html` (Jinja reads it).
- Copy text from the mock verbatim: "▶ Start", "✓ Complete", "Name…", "Printer", "Left in progress…",
  "Reopen", "Reset", "Roll N: pick a printer and your name first.", "Pick your name to sign this action.",
  "Where did it stop? (optional, saved as a note)", "Save as in progress", "Hide roll details", "Roll N details".
- Test only in the sandbox (`python mock_demo/run_mock.py`, port 5051). Restart it after editing the template.

## Review Focus

1. Encoder names list empty → no Name pickers; Start/Complete/panel actions fall back to the `askName` popup.
2. Busy printer picked on a row → existing confirm ("P2 is running … Put roll N on it too?") still shows; cancel leaves the row unchanged.
3. Typed note draft and row picks survive a re-render caused by picking on another row or selecting a roll.
4. Rolls without serials (special job 40170, data-sheet jobs) → EPC column shows "—", panel shows the existing Special job / Data sheet notice.
5. Running roll with no printer → printer picker shows "Printer", Complete still works; choosing "No printer" on a running roll takes it off.

---

### Task 1: Row decision logic (testable)

**Files:**
- Modify: `templates/index.html` (new block inside the roll tracking script section, wrapped in
  `/* roll-tracker-logic:start */` … `/* roll-tracker-logic:end */`)
- Create: `tests/roll_tracker_test.js`
- Create: `tests/test_roll_tracker.py` (runs the Node file, same pattern as `tests/test_floor_scan.py`)

**Interfaces:**
- Produces (pure, no DOM):
  - `rtRowAction(st, pick, namesOn) -> {kind: 'start'|'complete'|null, ready: bool, missing: {printer: bool, name: bool}}`
    `st` is `'pending'|'running'|'done'`; `pick` is `{printer?, name?}`; when `namesOn` is false the name is never missing.
  - `rtNeedText(n, missing) -> string` e.g. "Roll 9: pick a printer and your name first."
  - `rtEpcTail(epcStart, epcEnd) -> string` "9EA99–A2530", or "—" if either is empty.
  - `rtNextOpen(rolls, n, isDoneFn) -> number|null` next unfinished roll after n, wrapping to the first unfinished.

- [ ] **Step 1: Write failing tests** in `tests/roll_tracker_test.js` (extract the block by markers like `floor_scan_test.js`):
  - pending + `{}` → `{kind:'start', ready:false, missing:{printer:true, name:true}}`
  - pending + `{printer:'P1', name:'Sam'}` → ready true; pending + `{printer:'P1'}` with namesOn=false → ready true
  - running + `{}` → `{kind:'complete', ready:false, missing:{printer:false, name:true}}`
  - done → kind null
  - `rtNeedText(9,{printer:true,name:true})` === "Roll 9: pick a printer and your name first."; name only → "Roll 9: pick your name first."
  - `rtEpcTail('30340533AC3C9B060DB9EA99','30340533AC3C9B060DBA2530')` === "9EA99–A2530"; `rtEpcTail('', '')` === "—"
  - `rtNextOpen` over rolls 1–4 with 1,2 done, n=3 → 4; with 4 done, n=3 → null when 3 is the only open one being completed (exclude n).
- [ ] **Step 2:** `pytest tests/test_roll_tracker.py -q -o tmp_path_retention_policy=none --basetemp=/tmp/claude-0/s/670088992357/scratchpad/pt` → FAIL (markers not found).
- [ ] **Step 3:** Add the four functions between the markers.
- [ ] **Step 4:** Same pytest command → PASS.
- [ ] **Step 5:** Commit "Roll tracker: row action logic with tests".

### Task 2: Compact job list and header

**Files:** Modify `templates/index.html` (`renderFloor`, header part of `renderWork`, roll tracking CSS block near the existing `.floor` rules).

**Interfaces:**
- Consumes: existing `FLOOR`, `FFILTERS`, `runnersText`, `workStatus`, `openFolder`.
- Produces: `.fc` rows in the compact form; header markup with ids `#wh-prog` unchanged in meaning.

- [ ] **Step 1:** `renderFloor` rows: line 1 customer (bold) + status pill; line 2 ticket (mono) + title + `done/total` right-aligned; thin bar (done green, running blue); line 3 runner text plus `· due MM/DD`, or "On hold" / "Queued · due …" / "Nothing running". Selected row: teal tint + 3px left inset bar.
- [ ] **Step 2:** Header: line 1 `h2` customer, "ticket **T** · title · job number", status pill, then right side stacked bar + "**d**/N done · **r** running · **p** not started". Line 2 chips (UPC, size, inlay, "X labels · N rolls of L") then right side buttons: status button (Start job / Hold job / Resume job), Open folder, Print roll sheet, Job details. Remove `copyBtns` / `btLine`.
- [ ] **Step 3:** Keep important + ticket note banner and the "All N rolls done · Mark job complete" line.
- [ ] **Step 4:** Restart sandbox, open 40133, screenshot at 1440x900; compare against the mock.
- [ ] **Step 5:** Commit "Roll tracker: compact job list and header".

### Task 3: Roll table with per-row pickers and actions

**Files:** Modify `templates/index.html` (`rollRowHtml`, `rollBatchesHtml`, new `ENCODERS`, `ROW_PICK`, `ROW_NEED`, handlers, CSS).

**Interfaces:**
- Consumes: Task 1 functions; existing `PRINTERS`, `busyOn`, `RECS`, `recText`, `BATCH_OPEN`, `askName`, `api`, `openWork`, `loadFloor`.
- Produces:
  - `let ENCODERS = []` filled once by `loadEncoders()` from `GET /api/floor/config` (called in `loadFloor`).
  - `const ROW_PICK = {}` keyed `jobId:roll` → `{printer, name}`; `let ROW_NEED = null` → `{n, missing}`.
  - `rowPick(n, key, value)` (key `'printer'|'name'`), `rowAct(n)`, `rowSelect(n)`.
  - `rollWho(n, prompt) -> Promise<string|null>`: the row's picked name if any, else `askName(prompt)` when `ENCODERS` is empty.

- [ ] **Step 1:** Table head row: "# RECORDS", "EPC LAST 5 HEX / SERIALS", "PRINTER", "NAME", "ACTION". Batch headers keep caret + "Rolls a–b" + "x of y done" + mini bar.
- [ ] **Step 2:** Row = select button (number, glyph, record range, file tag as `title`) + EPC cell (`rtEpcTail` over serial range) + printer `<select>` (options from `PRINTERS.printers`, busy ones suffixed " · busy", plus "Printer" empty option) + name `<select>` ("Name…" + `ENCODERS`, hidden when `ENCODERS` is empty) + action button from `rtRowAction` (dashed class when not ready) or done time `MM/DD HH:MM done`. Done rows: both selects disabled showing printer and `completed_by`.
- [ ] **Step 3:** `rowPick`: pending → store pick, re-render the row only (keeps other drafts). Running + printer changed → confirm if `busyOn`, then `POST …/printer` with the row's name (or `rollWho`); "" → take off.
- [ ] **Step 4:** `rowAct`: not ready → `ROW_NEED = {n, missing}`, select the row, re-render; show `role="alert"` line with `rtNeedText` above the table and red outline on missing selects. Ready start → busy confirm, `POST …/printer {printer, operator}`. Ready complete → `POST …/rolls/n {status:'complete', operator}`, then select `rtNextOpen`. Clear the pick and `ROW_NEED`, `openWork`, `loadFloor(true)`.
- [ ] **Step 5:** Sandbox check on 40133: start roll 11 on P1 as Sam; complete roll 9 as Priya (selection moves on); press Start with nothing picked (alert + red); pick busy printer (confirm). Then empty Encoder names in Settings and confirm the popup path.
- [ ] **Step 6:** Commit "Roll tracker: per-row printer, name, start and complete".

### Task 4: Roll panel

**Files:** Modify `templates/index.html` (`rollPanelHtml`, `rollAction`, `renderWork` layout, CSS).

**Interfaces:**
- Consumes: `rollWho`, `ENCODERS`, existing `notesBlockHtml`, `loadJobHistory`, `copyRaw`.
- Produces: `let PANEL_OPEN = true` (persisted in `localStorage` key `jm_rt_panel`), `togglePanel()`; `let PANEL_NAME = ''`.

- [ ] **Step 1:** Layout: table flexes, panel fixed about 330px on the right; when closed, a vertical "« Roll N details" button replaces it and the table takes the width.
- [ ] **Step 2:** Panel header: "»" (aria-label "Hide roll details"), ‹, "Roll N of M", ›, status chip (glyph + label), then Reset + "Left in progress…" (running) or Reopen (done). Under it: status line ("on P3 · started by cash 12/16 08:15", "Done 12/16 01:25 by Sowmya", "Not started") and the panel Name select (hidden when `ENCODERS` empty).
- [ ] **Step 3:** `rollAction` signs with `PANEL_NAME`; if names exist but none picked, show "Pick your name to sign this action." and outline the select red; if no names, use `askName` as today. Keep Reset / Reopen confirms. Pause box inline under the header with the mock copy.
- [ ] **Step 4:** Body: "BARTENDER RECORDS" big range + Copy, "File X" + "N labels", then Serials / First EPC / Last EPC with Copy (last 5 hex bold). Remove the tag check block and `verifyEpc` call sites (keep `epcParts` only if used elsewhere; otherwise delete it and `VERIFY`). Keep Special job / Data sheet notices.
- [ ] **Step 5:** Tabs: "Roll N notes (k)", "Job notes (k)", "History", existing composer and history feed.
- [ ] **Step 6:** Sandbox: hide/show panel survives reload; pause roll 10 with a note as Dana (note appears on Roll 10 notes); reopen a done roll; 40170 shows the Special job notice; note draft kept after switching rolls.
- [ ] **Step 7:** Commit "Roll tracker: hideable roll panel".

### Task 5: Full sandbox pass

- [ ] **Step 1:** `python mock_demo/run_mock.py --reset`, then a Playwright script in the scratchpad drives: open 40133, start, complete, missing-pick alert, pause with note, reopen, reset, hide panel, job filter and search, open 40152 (Mark job complete), 40140 (Resume job), 40161 (Start job). `onlyErrors` console must be empty.
- [ ] **Step 2:** Run the whole test suite: `pytest -q -o tmp_path_retention_policy=none --basetemp=<scratch>` → all pass.
- [ ] **Step 3:** Screenshot at 1440x900 for the user; commit any fixes; push branch.
