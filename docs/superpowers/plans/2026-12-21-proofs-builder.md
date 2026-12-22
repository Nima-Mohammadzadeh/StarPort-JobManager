# Proof Builder (Proofs stage 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make a label proof inside Job Manager: pick a layout, type the label, set the encoding, review, and get a PDF filed in the Proofs library.

**Architecture:** The prototype's label engine becomes one page-free JavaScript file that turns a spec into a drawing and encoding values. The builder screen is a view in the main page. The browser sends the finished drawing to the server, which composes the proof page and turns it into a PDF with the host's Edge or Chrome.

**Tech Stack:** Flask, SQLite, plain JavaScript, `rollprint.to_pdf`, `node --test`, pytest. No new Python packages.

**Spec:** `docs/superpowers/specs/2026-12-21-proofs-design.md`, "Stage 2: the builder". Stage 1 is built (`proof_library.py`, `/api/proofs`). Stage 3 (jobs use proofs) is not part of this plan.

**Reference:** the prototype, `docs/proofs/Label_Spec_Builder.html`. Line numbers below are from that file.

## Global Constraints

- "No new Python packages: `openpyxl`, `pypdf` and the host PC's Edge or Chrome cover it."
- "Database changes are new steps appended to `migrations.py`. Shipped steps are never edited." Current is 6.
- "`Z:` may be unreachable. Nothing here may stop a job being made, and every failure is a plain message."
- The builder uses Job Manager's styling, sidebar and themes. None of the prototype's CSS or saving code comes across.
- The label drawing must not differ from what prints. Port drawing code as it is; don't tidy the numbers.
- `templates/index.html` is rendered by Jinja: no `${{` in JavaScript template literals.
- `CHANGELOG.md` gets a line under **Unreleased**. No version bump.
- Test only in the sandbox (`encoding-floor-sandbox` skill). Never point anything at `local.db`, `serial_registry/` or a Z: path.
- This folder is not a git repository. Skip the commit steps unless one exists, and say so in the report.
- `mock_demo/run_mock.py` and `tests/conftest.py` copy the app into a scratch folder. Both must copy the new `static/` folder, or the sandbox serves a blank builder.

## Review Focus

1. Customer or description holding `<`, `&` or quotes: shown literally in the drawing and the PDF (tasks 3, 5).
2. Make PDF pressed twice, or a draft saved on two PCs: one version is filed; the second gets "reload" (task 4).
3. Proofs folder unreachable during Make PDF: the draft stays saved and the message says so (task 5).
4. A proof that is only a draft: the library, pane and Export handle having no PDF (tasks 4, 7).
5. A large photo added to a label: refused with a plain message, not a failed save (tasks 4, 8).

## Files

| File | Holds |
|---|---|
| `docs/proofs/Label_Spec_Builder.html` | The prototype, unchanged, as the reference |
| `static/proofs/label-engine.js` | Encoding, barcodes, text fitting, drawing, PDF rows. No DOM |
| `static/proofs/qr.js` | The prototype's QR library (lines 1662-2770), loaded on demand |
| `static/proofs/builder.js`, `builder.css` | The builder screen |
| `templates/_proof_builder.html` | Its markup, included by `templates/index.html`. All ids start `pb-` |
| `proof_library.py` | Drafts, added to the existing module |
| `proof_pdf.py` | The proof page and its PDF |
| `app.py`, `migrations.py` | Endpoints; the `inlays` table |
| `tests/label_engine_test.js`, `tests/fixtures/label_art/`, `tests/test_proof_builder.py` | Tests |

## The spec object (used by every task)

The prototype's own format, so its saved files open:

```
{v: 1, size: "L"|"Y"|"S"|"B"|"W"|"C",
 fields: {customer, ref, qty, desc, item, upc, bctype, bcsrc, bctext, scheme, filter, gcp, plen, ssccext,
          assettype, hexprefix, epcbits, serfmt, sertext, serial, notes, inlay, epcmark, offs, xtra, cw, ch,
          clientcode, dmnumber, locking, printcolor},
 checks: {sd, sn, su, sb, nsDesc, nsItem, nsUpc, nsPlen, nsPfx}}
```

`offs` and `xtra` are JSON text, as in the prototype. New fields: `dmnumber` defaults to `N/A`, `printcolor` to `Black`, `locking` to `""` (one of `Permalock`, `Locked`, `Not locked`). `serial` defaults to `26000000001`. The prototype's `apname` and `apdate` are ignored on load.

---

### Task 1: Tools, reference and baseline

**Files:** Create `docs/proofs/Label_Spec_Builder.html` (copy).

- [ ] **Step 1:** Node and pytest are not installed on this PC. Ask the user before downloading either (name, source, size). Without Node the engine tests can't run; don't start task 2 without it.
- [ ] **Step 2:** Run `python -m pytest -q` and `node --test tests/`. Record any failure that exists before your changes.
- [ ] **Step 3:** Copy the prototype to `docs/proofs/`. Check it holds no real customer data first; if it does, stop and tell the user.

### Task 2: Label engine, encoding

**Files:** Create `static/proofs/label-engine.js`, `tests/label_engine_test.js`.

**Produces:** `LabelEngine` (`module.exports` under Node, `window.LabelEngine` in the browser) with `parseCode`, `prefixCheck`, `epcPlan`, `gtinCheck`, `upcModules`, `eanModules`, `code128Modules`, `dataMatrix`, `SIZES`, `INLAYS`, `SCHEMES`, `FILTERS`, `PRESETS`.

- [ ] **Step 1: Write the failing tests**

```js
const E = require('../static/proofs/label-engine.js');

test('MCC sample EPC', () => {
  const c = E.parseCode('719195001340');
  const plan = E.epcPlan('SGTIN-96', {filter: 1, plen: 7, prefix: '0719195', gtin14: c.g14});
  assert.strictEqual(plan.make(26000000001n).hex, '30342BE56C0021860DB88401');
});
test('11 digits gets its check digit', () => assert.strictEqual(E.parseCode('71919500134').upc, '719195001340'));
```

Add one `make` case per remaining scheme (SGTIN-198, SSCC-96, GRAI-96, GIAI-96, customer prefix), with expected hex taken by running the same inputs through the unchanged prototype in a browser. Add one in `tests/test_proof_builder.py` asserting `generators.generate_epc('719195001340', 26000000001) == '30342BE56C0021860DB88401'`.

- [ ] **Step 2:** Run `node --test tests/label_engine_test.js`. Expect: cannot find module.
- [ ] **Step 3:** Move prototype lines 2771-3000 (`ENCODERS` block) into the file unchanged, wrapped for both environments.
- [ ] **Step 4:** Run both test files. Expect pass.

### Task 3: Label engine, drawing

**Files:** Modify `static/proofs/label-engine.js`; create `static/proofs/qr.js`, `tests/fixtures/label_art/`.

**Produces:**
- `setMeasurer(fn(text, px) -> width)` (browser default: canvas; tests: `(t, fs) => t.length * fs * 0.55`)
- `render(spec) -> {inner, W, H, lcode, encoding: {first, last, plan} | null, issues: [{lv, text, step, field}], open: [string], placeholders: [string]}` (`W`, `H` in 1/100 inch)
- `proofArt(result, inlayHref | null) -> svgString` (label, antenna behind the print, size arrows)
- `pdfRows(spec, result) -> [[label, value], ...]`

- [ ] **Step 1: Write the failing tests**

```js
test('each standard layout draws as saved', () => {
  for (const k of ['L','Y','S','B','W']) for (const v of [1,2,3])
    assert.strictEqual(E.render(specFor(k, v)).inner, fixture(k + v));   // UPDATE_FIXTURES=1 writes them
});
test('typed markup stays text', () => {
  const r = E.render(specFor('L', 1, {desc: 'A <b> & "C"'}));
  assert.ok(r.inner.includes('&lt;b&gt;') && !r.inner.includes('<b>'));
});
test('waiting ticks are listed', () => assert.ok(E.render(specFor('L', 1, {}, {nsUpc: true})).open.includes('UPC / EAN')));
test('PDF rows for an SGTIN', () => assert.deepStrictEqual(labels(spec),
  ['Customer','UPC Number','Datamatrix Number','Data Format','Company Prefix','Item Reference',
   'Initial Serial No','EPC Hex Value','Locking Status','Filter Value']));
test('print colour never reaches the PDF', () => assert.ok(!JSON.stringify(E.pdfRows(red, E.render(red))).includes('Red')));
test('arrows give inches and millimetres', () => assert.match(E.proofArt(E.render(specFor('W',1)), null), /3 in[\s\S]*76\.2 mm/));
```

Also: a non-UPC label's second row is `Item`; a GIAI label shows its own parts and no `Item Reference`.

- [ ] **Step 2:** Run. Expect failures.
- [ ] **Step 3:** Port prototype lines 3002-3111 and 3151-3183, and the logic of `workOutEncoding` and `drawLabel` (3205-3296). Replace every page read: `$(id).value` with `spec.fields`, `$(ns*).checked` and `M.show` with `spec.checks`, `st.size` with `spec.size`, `M.offs`/`M.xtra` with the parsed JSON. Drop `findOverlap` (it checked the prototype's own saved jobs; Job Manager's serial registry does this for real jobs). Keep the SAMPLE mark.
- [ ] **Step 4:** Move the QR library to `qr.js`; `render` reports a `bad` issue if a QR label is drawn before it loads.
- [ ] **Step 5:** Open the prototype and compare all 15 layouts by eye before saving the fixtures. Run tests; expect pass.

### Task 4: Drafts in the library

**Files:** Modify `proof_library.py`; test `tests/test_proof_builder.py` (reuse the fixtures in `tests/test_proof_library.py`).

**Produces:**
- `fields_from_spec(spec) -> dict` of `FIELDS`. `item` is the UPC digits, else the item number, else the description. `width`/`height` come from `spec['w']`, `spec['h']`, which the builder adds.
- `save_draft(conn, proof_id | None, spec, base, who, now) -> {proof_id, version_id, pf_number, n}`. `base` is the stored spec text the editor loaded (`None` for a new draft); a mismatch raises 409.
- `file_draft(conn, version_id, base, pdf, who, now) -> {proof_id, version_id, pf_number}`
- `SPEC_LIMIT = 2_000_000` bytes of JSON; larger raises "The images on this label are too big. Use smaller ones."

Rules: drafts have `state='draft'`, `source='builder'`, no PDF, and take their `PF-` number when first saved. A proof has at most one draft; saving again updates it. A new proof takes its details from the spec when saved; an existing proof takes them only when the PDF is made.

- [ ] **Step 1: Write the failing tests**, named:
  `test_first_save_makes_a_proof_and_one_draft`, `test_saving_again_updates_the_same_draft`,
  `test_saving_over_someone_elses_change_is_refused` (409),
  `test_revising_leaves_the_approved_version_in_use`,
  `test_pdf_turns_the_draft_into_awaiting_and_supersedes_older_unapproved`,
  `test_filing_the_same_draft_twice_is_refused` (409, one PDF on disk),
  `test_new_proof_for_an_item_that_has_one_is_refused` (409, `DUPLICATE`),
  `test_a_draft_only_proof_is_not_in_the_export`, `test_oversized_spec_is_refused`.
- [ ] **Step 2:** Run; expect `AttributeError`.
- [ ] **Step 3:** Implement, using `_file_pdf`, `_supersede_older`, `log` (kinds `saved`, `pdf`). Add both kinds to `PR_LOG` in `templates/index.html`. Change `export_workbook` to skip drafts.
- [ ] **Step 4:** Run both proof test files; expect pass.

### Task 5: Proof page, PDF and endpoints

**Files:** Create `proof_pdf.py`; modify `app.py`; test `tests/test_proof_builder.py`.

**Produces:**
- `proof_pdf.page_html(art_svg, rows, inlay, pf_number, n) -> str`
- `proof_pdf.make(html) -> (bytes | None, error | None)` (temp folder, `rollprint.to_pdf`)
- `POST /api/proofs/drafts` `{proof_id, spec, base}` → `save_draft`
- `POST /api/proofs/versions/<vid>/make-pdf` `{base, art, rows}` → `file_draft`

Page, from the spec: "5.75 x 5.5 in, one page"; a grey bar "RFID Tag: EOS 241" (inlay `EOS-241-M830` reads `EOS 241`); the drawing centred; bold italic "TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL. TAG ORIENTATION MAY VARY."; the rows with labels right-aligned; a grey rule; one small grey line `PF-… · v2`. Nothing else.

Put the drawing in the page as `<img src="data:image/svg+xml;base64,…">`, never inline: it comes from the browser, and an image can't run script or load files. Escape every row value.

The PDF is made before anything is written, so the database isn't held while the browser runs. Refuse (400) when any `ns*` tick is set ("Waiting on the customer: …") or `locking` is blank ("Choose the locking status").

- [ ] **Step 1: Write the failing tests** (patch `rollprint.to_pdf` to write `%PDF-` bytes):
  `test_page_has_the_bar_line_and_footer`, `test_page_escapes_rows_and_embeds_art_as_an_image`,
  `test_make_pdf_files_it_and_marks_awaiting`, `test_waiting_tick_blocks_the_pdf`,
  `test_missing_locking_status_blocks_the_pdf`, `test_no_browser_keeps_the_draft` (message ends "The draft is saved."),
  `test_unwritable_proofs_folder_keeps_the_draft`.
- [ ] **Step 2:** Run; expect 404s.
- [ ] **Step 3:** Implement. Endpoints follow `_proof_write` (`app.py:1101`).
- [ ] **Step 4:** Run; expect pass.

### Task 6: Inlays list

**Files:** Modify `migrations.py`, `app.py`, `templates/index.html` (Settings); test `tests/test_proof_builder.py`, `tests/test_migrations.py`.

**Produces:** step 7 `inlays(name TEXT PRIMARY KEY, size_key TEXT, drawing TEXT)` seeded with the six inlays at prototype line 2781; `GET /api/inlays -> [{name, size_key, drawing}]`; `POST /api/inlays` `{name, size_key, drawing}`; `DELETE /api/inlays/<name>`. `drawing` is a data URL, SVG or PNG, at most 500 KB.

- [ ] **Step 1: Write the failing tests:** six seeded rows; upload a PNG and read it back; a JPEG and an oversized file are refused.
- [ ] **Step 2:** Run; expect failure.
- [ ] **Step 3:** Implement, plus a Settings section "Inlays" (name, size, drawing preview, upload). An antenna is drawn centred and fitted within the label; with no drawing, a plain dashed outline.
- [ ] **Step 4:** Run; expect pass. EOS-241's drawing comes from the MCC sample PDF: ask the user for it, and leave the outline if it isn't available. The sample is customer data and stays out of the repo.

### Task 7: Builder screen

**Files:** Create `templates/_proof_builder.html`, `static/proofs/builder.js`, `static/proofs/builder.css`; modify `templates/index.html`, `mock_demo/run_mock.py`, `tests/conftest.py`.

**Consumes:** tasks 3, 5, 6.

**Produces:** `builderOpen({proofId, spec, base})`; `builderSpec() -> spec`; `builderApply(spec)`.

- View `proofbuilder`, with **Proofs** staying highlighted in the sidebar. Steps: `1 Label`, `2 Encoding`, `3 Review and proof`, with the preview beside the form. Field labels, hints and the step logic follow prototype lines 342-474 and `updateChrome` (3327).
- Proofs header: **New proof** (primary) opens the builder; the existing upload button becomes **Add PDF**. The pane's **Revise** opens the builder with the newest version's spec, or one filled from the proof's details when it has none. A draft's pane says "Draft, no PDF yet" with **Continue**, in place of the PDF preview and Print.
- **Spec sheet** (step 1): the 5 sizes × 3 layouts drawn by `render`, with the inlay name. Clicking applies size, inlay and what prints. A Print button prints only the sheet.
- **Save draft** on every step. **Make PDF** on step 3: saves, then posts `proofArt` and `pdfRows`. Disabled while running, and while there is a `bad` issue, a waiting tick or a placeholder. On success, open the proof's pane.
- Leaving with unsaved changes asks first. The `/api/stamp` refresh must not reset an open builder.

- [ ] **Step 1:** Build it. Use the app's existing classes (`.btn`, `.seg`, form rows) before adding CSS.
- [ ] **Step 2:** Add `static/` to both copy lists. Restart the sandbox.
- [ ] **Step 3: Check in the browser:** New proof → type the MCC sample values → step 3 shows EPC `30342BE56C0021860DB88401` → Make PDF → the proof is in the list as Awaiting approval and its PDF opens. Then: a waiting tick disables Make PDF; a saved draft reopens with every field; light, dark, and 820 px wide; no console errors.

### Task 8: Editing on the label

**Files:** Modify `static/proofs/builder.js`, `_proof_builder.html`, `builder.css`.

**Consumes:** `builderSpec`, `builderApply`.

- Port from the prototype: added items and the toolbar (3089-3120, 3491-3665), drag, snap, guides and keyboard moves (3381-3440), undo and redo (3668-3678), reset positions and zoom. Positions are written to `fields.offs` and `fields.xtra`.
- Images are PNG, JPEG or WebP, scaled in the browser to at most 600 px on the long side before they are stored.
- **Open spec file:** reads a prototype `.json` job file (`downloadJobFile`, line 3862, gives its shape), fills any new field with its default, and opens it as an unsaved draft. A file that isn't one says "That is not a Label Spec Builder file."

- [ ] **Step 1:** Port and wire up.
- [ ] **Step 2: Check in the browser:** drag the barcode, undo, redo; arrow keys move and Delete removes; add an image; save, reopen, positions held; the PDF shows what the preview shows; open a file saved by the prototype.

### Task 9: Demo data and finish

**Files:** Modify `mock_demo/seed_demo.py`, `CHANGELOG.md`, `docs/superpowers/specs/2026-12-21-proofs-design.md` if anything was built differently.

- [ ] **Step 1:** Seed one draft and one builder-made proof.
- [ ] **Step 2:** `CHANGELOG.md`, under Unreleased → Added: "Proof builder: pick a layout, type the label and Job Manager makes the proof PDF."
- [ ] **Step 3:** Run all of pytest and `node --test tests/`.
- [ ] **Step 4:** Make a PDF in the sandbox and show the user beside the MCC sample. They judge the layout and the fonts.
