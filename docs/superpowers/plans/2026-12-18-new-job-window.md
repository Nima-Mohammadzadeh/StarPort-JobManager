# New job window layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rearrange the New job window to the user's mock so a whole job fits one 1920×1080 screen, with the totals in a strip at the top and missing fields marked where they are.

**Architecture:** Same fields and element IDs in `templates/index.html` (`#ov-new`). New grid and CSS, a top totals strip built from a pure `njSummary`, and the required-field checks collected by a pure `njProblems` with `njAttention` for the footer text. All three live between `/* new-job-logic:start */` and `/* new-job-logic:end */` and are tested in Node.

**Tech Stack:** Flask/Jinja single template with inline JS and CSS; Node `node:test`; Playwright for screenshots and checks.

**Spec:** `docs/superpowers/specs/2026-12-18-new-job-window-design.md`

## Global Constraints

- Screenshots and checks at 1920×1080, sandbox only (`python mock_demo/run_mock.py --reset`, port 5051); never port 5050, `local.db` or `serial_registry`. Restart the sandbox after each template edit.
- Keep every existing element ID in `#ov-new`; no API, saving, serial or matching change.
- Every check in `submitNewJob` still runs; the duplicate ticket check stays first.
- No `${{` inside JS template literals (Jinja).
- One line in `CHANGELOG.md` under Unreleased → Changed; no version bump.
- Commits end with the session attribution lines.

## Review Focus

- Special job (no UPC) and data sheet jobs: the strip must show their own text, never "NaN" or empty cells. Tested in `njSummary` (Task 2) and the special shot (Task 5).
- Overage with no labels per roll, or Qty per DB file larger than the total: Rolls cell shows "—" with the file count, one file. Tested in Task 2.
- Fixing a field after an error: its red mark and message clear on input, and the footer count drops. Checked in Task 5 (`fix clears`).
- Long folder text or a long template path must not widen the window or force scrolling. Checked in Task 5 (`fits`, with a long customer name).
- Pressing Create with everything filled still creates the job and closes the window. Checked in Task 5 (`creates`).

---

### Task 1: Before screenshots and the shoot script

**Files:**
- Create: `docs/superpowers/screenshots/new-job/shoot.js`
- Create: `docs/superpowers/screenshots/new-job/before-{1-standard,2-special,3-dark,4-tablet}.png` (replaces the peek `before-1-new-job.png`, which is removed)

**Interfaces:**
- Produces: `node docs/superpowers/screenshots/new-job/shoot.js before|after`. Writes `<mode>-1-standard.png` … `<mode>-4-tablet.png`; in `after` mode prints `PASS`/`FAIL name — detail` for the checks in Task 5 and exits non-zero on any FAIL, page error or console error.

- [ ] **Step 1:** Write `shoot.js` on the pattern of `docs/superpowers/screenshots/backups-page/shoot.js`. Shots:
  1. `1-standard`, 1920×1080: fill ticket 2022880, Customer "Tops Products", PO 4500128833, Part # 106-STK006E, size `1" x 2"`, inlay Dogbone, notes "Customer wants rolls wound out.", UPC (the first job UPC from `/api/jobs`), Quantity 10000, Overage 2, Labels per roll 1000; leave Item empty, click Create.
  2. `2-special`: Special type, customer and item filled, quantity 500.
  3. `3-dark`: shot 1 with `document.documentElement.dataset.theme='dark'`.
  4. `4-tablet`: shot 1 at 820×1180.
- [ ] **Step 2:** Start the sandbox, run `node docs/superpowers/screenshots/new-job/shoot.js before`. Expected: four PNGs, exit 0. Look at each.
- [ ] **Step 3:** Commit the script and the before shots; `git rm` the old `before-1-new-job.png`.

### Task 2: Pure logic, test first

**Files:**
- Create: `tests/new_job_test.js`
- Modify: `templates/index.html` (new marker block just above `function openNewJob`)
- Modify: `tests/test_roll_tracker.py` (add `test_new_job_node_tests`, same shape as `test_backups_node_tests`)

**Interfaces:**
- Produces:
  - `njSummary(s) -> {total, serials, rolls, folder}`; each of the first three is `{main: string, sub: string}`, `folder` is a string. Input `s = {type: 'standard'|'special', qty, ov, total, lpr, files: number[]|null, serials: {from, to, note}|null, sheetRandom: bool, folder: string}`. Numbers are formatted with `toLocaleString('en-US')`. Empty values show `'—'`.
  - `njProblems(v) -> [{field, label, msg}]`, with `v = {type, customer, title, by, upc, qty, sheet}`, in screen order customer, title, upc, qty, by. `field` is the `N()` key (`customer`, `title`, `upc`, `qty`, `by`).
  - `njAttention(problems) -> string`.
  - `tplFolder(path) -> string`: the path up to and including its last `\` or `/`.

- [ ] **Step 1: Write the failing tests** in `tests/new_job_test.js` (extract the block with the same regex + `new Function` pattern as `tests/backups_test.js`):

```js
test('total shows the overage under it', () => {
  const s = njSummary({type: 'standard', qty: 10000, ov: 2, total: 10200, lpr: 1000, files: [10200], serials: {from: 26000049301, to: 26000059500, note: ''}, folder: 'Tops \\ 1" x 2"'});
  assert.deepStrictEqual(s.total, {main: '10,200', sub: '10,000 + 2%'});
  assert.deepStrictEqual(s.serials, {main: '26,000,049,301 – 26,000,059,500', sub: ''});
  assert.deepStrictEqual(s.rolls, {main: '11', sub: 'last 200 · 1 file'});
});
test('nothing filled shows dashes', () => {
  const s = njSummary({type: 'standard', qty: 0, ov: 0, total: 0, lpr: 0, files: null, serials: null, folder: ''});
  assert.deepStrictEqual([s.total.main, s.serials.main, s.rolls.main, s.folder], ['—', '—', '—', '—']);
});
test('special job without a sheet has no serials', () => {
  assert.deepStrictEqual(njSummary({type: 'special', qty: 500, ov: 0, total: 500, lpr: 0, files: null, serials: null, folder: 'X'}).serials, {main: 'None', sub: 'special job'});
});
test('random EPC sheet', () => {
  assert.strictEqual(njSummary({type: 'special', qty: 500, ov: 0, total: 500, lpr: 0, files: [500], serials: null, sheetRandom: true, folder: 'X'}).serials.main, '500 random EPCs');
});
test('no labels per roll still counts files', () => {
  assert.deepStrictEqual(njSummary({type: 'standard', qty: 900, ov: 0, total: 900, lpr: 0, files: [500, 400], serials: null, folder: 'X'}).rolls, {main: '—', sub: '2 files'});
});
test('even rolls have no last-roll note', () => {
  assert.strictEqual(njSummary({type: 'standard', qty: 2000, ov: 0, total: 2000, lpr: 1000, files: [2000], serials: null, folder: 'X'}).rolls.sub, '1 file');
});
test('required fields in screen order', () => {
  const p = njProblems({type: 'standard', customer: '', title: ' ', by: '', upc: '', qty: '', sheet: ''});
  assert.deepStrictEqual(p.map(x => x.field), ['customer', 'title', 'upc', 'by']);
  assert.strictEqual(p[1].msg, 'Item / description is required');
});
test('quantity needed with a UPC or a data sheet', () => {
  assert.deepStrictEqual(njProblems({type: 'standard', customer: 'a', title: 'b', by: 'c', upc: '012345678905', qty: '', sheet: ''}).map(x => x.field), ['qty']);
  assert.strictEqual(njProblems({type: 'special', customer: 'a', title: 'b', by: 'c', upc: '', qty: '', sheet: 'cdo'})[0].msg, 'Quantity is required for a data sheet');
  assert.deepStrictEqual(njProblems({type: 'special', customer: 'a', title: 'b', by: 'c', upc: '', qty: '', sheet: ''}), []);
});
test('footer text', () => {
  assert.strictEqual(njAttention([]), '');
  assert.strictEqual(njAttention([{label: 'Item / description'}]), '1 field needs attention: Item / description');
  assert.strictEqual(njAttention([{label: 'Customer'}, {label: 'UPC'}]), '2 fields need attention: Customer, UPC');
});
test('template folder', () => {
  assert.strictEqual(tplFolder('Z:\\Master Templates\\Tops Products\\a.btw'), 'Z:\\Master Templates\\Tops Products\\');
  assert.strictEqual(tplFolder('/srv/t/a.btw'), '/srv/t/');
  assert.strictEqual(tplFolder('a.btw'), '');
});
```

- [ ] **Step 2:** `node --test tests/new_job_test.js` → FAIL, markers not found.
- [ ] **Step 3:** Implement the four functions in the marker block. Messages, copied exactly: `Customer is required`, `Item / description is required`, `A standard job needs a UPC. Choose Special for jobs without one.`, `Quantity is required when there is a UPC`, `Quantity is required for a data sheet`, `Enter your name`. Labels: `Customer`, `Item / description`, `UPC`, `Quantity`, `Your name`. Serials `sub` carries `s.serials.note` as given. Rolls `sub` joins `last N` (only when there is a remainder) and `N file(s)` with ` · `.
- [ ] **Step 4:** `node --test tests/new_job_test.js` → all pass; add `test_new_job_node_tests` and run `python -m pytest tests/test_roll_tracker.py -q` → pass.
- [ ] **Step 5:** Commit.

### Task 3: Layout, strip and template rows

**Files:**
- Modify: `templates/index.html` (`#ov-new` markup, `updateSummary`, `renderTemplateMatch`, `searchTemplates` rows, CSS)

**Interfaces:**
- Consumes: `njSummary`, `tplFolder` (Task 2).
- Produces: `#n-strip` with four cells `#ns-total`, `#ns-serials`, `#ns-rolls`, `#ns-folder` (each holds `.v` main and `.s` sub), and `#n-spill` under it. `#n-summary` is removed.

- [ ] **Step 1:** Markup in the order of the spec's Goals. Modal gets class `nj` and `width:min(1440px,100%)`. The strip sits between `.m-head` and `.m-body`. Section titles "Ticket and product" and "Encoding" use a new `.nj-sec` (uppercase, 11.5px, muted, letter-spaced). The left column has a `grid3` with ticket, due and PO, and another with Part #, size and inlay. The right column has a new `.grid4` for qty, overage, lpr and qtydb; qtydb gets `placeholder="One file"` and loses the hint. The two columns are split by a vertical rule.
- [ ] **Step 2:** `updateSummary` builds the `njSummary` input from the same values it uses today. Serials note: `''` for estimated, `your start`, `skips N`, `fills a gap`, or the sheet's `epc_note`. Files come from `dbSplit(total, per)` when there is a UPC or a sheet. It renders the cells and puts the spill text in `#n-spill` (hidden when empty).
- [ ] **Step 3:** Template rows: the name and the reason tags on one line; `<small>` shows `tplFolder(file_path)` with `title` set to the full path. `.tlist` gets `max-height:150px`.
- [ ] **Step 4:** Media query `@media (max-width:900px)`: `.nj .cols`, `.grid4` to two columns and strip cells to two by two. Dark: the strip uses `var(--sunk)`, the cells `var(--surface)`.
- [ ] **Step 5:** Restart the sandbox and run `shoot.js after`. The checks from Task 5 are not written yet, so look at the shots: the layout matches the mock and there are no page errors. Commit.

### Task 4: Inline required-field errors

**Files:**
- Modify: `templates/index.html` (`submitNewJob`, `openNewJob`, CSS)

**Interfaces:**
- Consumes: `njProblems`, `njAttention` (Task 2).
- Produces: `njMark(problems)` puts `.bad` on each field's input, inserts `<div class="fieldmsg bad nj-err" data-for="<field>">msg</div>` after its `label.f`, and fills `#n-msg` with the `njAttention` text, whose field names are `<a>` links that focus the field. `njClear(field)` removes one field's mark.

- [ ] **Step 1:** In `submitNewJob`, the duplicate ticket check stays first. Then `const p = njProblems({...})`; if `p.length`, call `njMark(p)`, focus the first field and return. The individual customer, item, name, standard-UPC and quantity checks are removed; the remaining checks are unchanged.
- [ ] **Step 2:** Every `.nj-err` and `.bad` goes on `openNewJob`. An `input` listener on each of the five fields calls `njClear(field)` and recounts the footer from what's still marked.
- [ ] **Step 3:** CSS: `textarea.i.bad` and `input.i.bad` get a red-soft background (dark variant already exists for inputs).
- [ ] **Step 4:** Restart the sandbox, then `shoot.js after` and look at shot 1: a red Item box, the message under it and the footer text. Commit.

### Task 5: Checks, after shots, CHANGELOG, full suite

**Files:**
- Modify: `docs/superpowers/screenshots/new-job/shoot.js`, `CHANGELOG.md`
- Create: `docs/superpowers/screenshots/new-job/after-*.png`

- [ ] **Step 1:** Add the `after` checks:
  - `fits`: the modal bottom is at most 1080 and has no inner scroll (`scrollHeight <= clientHeight + 1` on `.m-body`). Run it once more with customer "Tops Products International Packaging Division Holdings".
  - `strip`: `#ns-total .v` is "10,200" and `#ns-rolls .v` is "11".
  - `three across`: ticket, due and PO tops within 2px.
  - `inline error`: `#n-title` has `.bad` and `.nj-err[data-for=title]` is visible.
  - `footer`: `#n-msg` text is "1 field needs attention: Item / description".
  - `fix clears`: typing in Item removes `.bad` and the message, and `#n-msg` is empty.
  - `creates`: fill Item, choose Automatic, click Create; the window closes and a toast contains "created".
  - `special strip`: on shot 2, `#ns-serials .v` is "None".
  - `tablet`: no horizontal scroll at 820px.
- [ ] **Step 2:** Run `shoot.js after` → all PASS, exit 0. View all four after shots next to the before shots.
- [ ] **Step 3:** CHANGELOG under Unreleased → Changed: `- New job window: wider, with the totals in a strip across the top, ticket, due date and PO on one row, shorter template rows, and missing fields marked in red where they are (the footer says how many need attention). Fits a 1920×1080 screen without scrolling.`
- [ ] **Step 4:** Stop the sandbox and run the full suite with `timeout 290 python -m pytest -q -o tmp_path_retention_policy=none --basetemp=<scratchpad>/pt` → all pass.
- [ ] **Step 5:** Commit. Then do the whole-branch review (code-reviewer, opus) and the finishing steps.
