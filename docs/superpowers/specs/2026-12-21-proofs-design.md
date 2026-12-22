# Proofs section (design)

**Why:** proofs live in `Z:\Proofs` and an Excel registry a coworker keeps by hand. People dig through folders or
open a separate lookup app to find one. New proofs are made outside Job Manager, in no fixed format. Job Manager
only looks a proof up when a job is made, and only by UPC, so 263 of the 872 proofs (the Non-UPC ones) can never
match a job. The Encoding team wants proofs organized and ready before jobs are made, a fast way to make one from
the requirements that reach its inbox, and proofs that look like the MCC plant's.

**Goals**
- One place in Job Manager to find, preview and open any proof.
- Make a proof in a few minutes, in the MCC layout, from a UPC or item, a size and an inlay.
- Keep every revision as a version, with who, when and the reference it came from.
- See which proofs are drafts, waiting on approval, or approved.
- New jobs find their proof, UPC or not.

**Non-goals**
- Talking to customers. Other teams do that. Job Manager records the result and sends nothing.
- Any link to BarTender. The builder's standard layouts (L1 to W3) stay the shared reference.
- Blocking a job that has no approved proof. That is item 6 in `docs/ideas-later.md`, for later.
- Cleaning up or merging customer names from the old registry.
- A fillable PDF. A finished PDF is fine.

**Anti-goals**
- A label drawing on the proof that differs from what prints. The existing print match must not get worse.
- A builder that looks or behaves like a different app from the rest of Job Manager.
- Moving, renaming or deleting any PDF that came from the old registry.
- Internal details (log, references, who approved) showing on the customer's PDF.

## Constraints
- Flask, SQLite and plain JavaScript, as now. No new Python packages: `openpyxl`, `pypdf` and the host PC's Edge or
  Chrome (already used for roll sheets, `rollprint.to_pdf`) cover it.
- Database changes are new steps appended to `migrations.py`. Shipped steps are never edited.
- `Z:` may be unreachable. Nothing here may stop a job being made, and every failure is a plain message.
- Release rules in `CLAUDE.md`: a `CHANGELOG.md` line per stage, no version bump.

## Approaches
The builder (picked: C)
- A. Bring the prototype in whole as its own page and restyle it. Fast, but it stays a restyled other app with
  29 KB of its own styling and no tests.
- B. Rewrite all of it into the main screen's code. Uniform, but it rebuilds 4,000 working lines and risks the
  print match.
- **C. Slim it first, then build the screen natively.** Keep the label engine and the editor logic, drop what Job
  Manager already does, and build the screen with Job Manager's own styling. Picked: the print logic gets tests it
  lacks today, and the result looks like Job Manager.
- D. Leave it standalone and import its files. Stays two tools.

The PDF (picked: A)
- **A. The host PC's browser makes it, unseen.** The same drawing as on screen becomes the PDF, filed and logged
  automatically. Picked: one drawing engine, and the host already prints roll sheets this way.
- B. A PDF-drawing package on the server. A second drawing engine that can drift from the screen.
- C. "Print, save as PDF" by hand. Naming, filing and logging are left to each person.

The registry (picked: A)
- **A. Job Manager owns it.** The Excel rows come in once. Picked: it is the only way to version, approve and
  link Non-UPC proofs.
- B. Excel stays the master and Job Manager only reads it.

## What a proof is
- A **proof** is one label for one customer: a UPC or an item name, a size and an inlay. It has one or more
  **versions**. Each version is one PDF.
- A version is in one of these states:

  | State | Meaning |
  |---|---|
  | Draft | Saved in the builder, no PDF yet. May have "waiting on customer" items |
  | Awaiting approval | The PDF is made and filed |
  | Approved | Encoding marked it approved, with a date, who, and a reference |
  | Superseded | A newer version took its place. Still viewable |

- The proof's own state is the state of its newest version. A proof with an approved version and a newer draft
  shows both: "Approved (v2), v3 in draft". Jobs use the newest approved version.
- **Revise** copies the newest version's spec into a new draft.
- **When a version is superseded:** an approved version stays in use until a newer version is approved. Only then
  does it become Superseded. A version that was never approved is superseded as soon as a newer PDF is made.
- **Mark approved** asks for the date, who approved and a reference (email subject, ticket number). All three are
  saved. Approval can be undone, and that is logged too.
- **Numbers:** every version has its own `PF-` number, as in the old registry, where each revision got a new one.
  Imported versions keep theirs. For a new version Job Manager makes up the number (`PF-` and 16 random hex
  digits) before the PDF is made, so it can be printed on the PDF and used in the file name. The file's SHA-256 is
  saved beside it as the checksum. The proof itself is the group its versions belong to; people see it as
  customer and item, with "v1", "v2" counting its versions in order.
- A proof can also get a version from **a PDF made elsewhere** (uploaded), for labels the builder can't draw.
- **Log:** every create, save, PDF made, revise, approve, undo, export, import and upload is a log line with the
  time, who, the proof and version, and the detail (reference, file, checksum). The log shows on the proof's pane
  and is never printed on the PDF.

## Stage 1: the library
- A **Proofs** item in the sidebar, under Jobs. It shows a count of proofs in Draft or Awaiting approval.
- The page: a search box (customer, UPC, item, description, proof number), filters for state, customer, size and
  UPC or Non-UPC, and one row per proof.

  ```
  Proofs                                            [Import old registry] [Export] [New proof]
  [Search customer, UPC, item...]  State [All]  Customer [All]  Size [All]
  CUSTOMER      ITEM / UPC      DESCRIPTION           SIZE           INLAY     STATE              UPDATED
  Central       719195001340    3D PRO FINCH LOVERS   1.764 x 0.718  EOS-241   Approved (v2)      12/18
  AB&R          Stock 3x1                             3.00 x 1.00              Approved           05/12/25
  Jakes Lures   052702100021                          2.91 x 0.47    EOS-430   Awaiting approval  12/20
  ```
- Clicking a row opens a pane, like the job pane: the PDF preview, the details, the versions with their states,
  the log, and the buttons Open PDF, Print, Open folder, Revise, Mark approved.
- The host PC reads the PDF from its saved path and serves it to the browser. Only paths saved in the proofs
  tables are served. If the file can't be read, the pane says so and shows the path.
- **Import old registry** reads the workbook at the configured path (`[proofs] registry`), sheet "Proof Registry"
  and sheet "Proof Revisions". Each master row becomes a proof with one version, keeping its `PF-` number, path,
  checksum, dates, notes and item description. Each revisions row becomes a superseded version of the proof named
  in its "Replacement Proof ID". Imported versions are **Approved** and marked "from the old registry", because
  jobs already use them as the approved proof. Running it again adds only `PF-` numbers it doesn't have. It never
  writes to the workbook or touches a PDF. It reports how many came in and how many were skipped.
- **Export** downloads a workbook with a "Proof Registry" sheet in the old column order, one row per current
  version. The old workbook on `Z:` is left as it is.
- Other PCs refresh through the existing change marker (`/api/stamp`), as Jobs does.

## Stage 2: the builder
Source: the Label Spec Builder prototype (`Label_Spec_Builder.html`, 214 KB). It is added to the repo under
`docs/proofs/` when this stage starts, as the reference to port from.

Slimming, before any screen work:
- **Label engine** (kept as-is, about 49 KB): encoding for the six schemes, barcodes (UPC, EAN, Code 128, Data
  Matrix), text fitting, and drawing the label as SVG. It becomes one file with no knowledge of the page. It takes
  a spec and returns the drawing and the encoding values.
- **Editor** (kept, about 39 KB): the controls, drag, snap, undo and images, moved onto the new screen.
- **QR code library** (55 KB): its own file, loaded only when a label uses a QR code.
- **Dropped:** the prototype's styling, page frame and all its saving code (browser storage, job files, shared
  folder).
- **Tests on the engine**, run with `node --test` like the Jobs screen logic:
  - UPC `719195001340` with first serial `26000000001` gives EPC `30342BE56C0021860DB88401` (the MCC sample), and
    the same value as `generators.generate_epc`.
  - One case per scheme.
  - A saved reference drawing for each standard layout, so a change that shifts the print look fails.

The screen, built with Job Manager's styling, sidebar and themes:
- Opened by **New proof**, **Revise**, or from a job (stage 3). Three steps, as in the prototype: Label, Encoding,
  Review and proof.
- **Spec sheet:** the prototype's catalog of standard layouts (each size with its layouts 1 to 3 and inlay) comes
  across. A **Spec sheet** button in step 1 opens it, drawn by the label engine so it always matches; clicking a
  layout applies its size, inlay and what prints, and returns to the builder. It can be printed, as now.
- **First serial:** filled with Job Manager's standard start (`SERIAL_START_DEFAULT`, `26000000001`), not the
  prototype's `26000000000`, so the proof shows the serials a job would use. It can still be changed.
- Added to what the prototype asks for: client item code, Data Matrix number (default N/A), **locking status**
  (Permalock, Locked, Not locked; no default, so the encoder must choose) and **print colour** (default Black).
  Print colour is internal: it is saved with the spec for the ribbon check and never shown on the PDF.
- "Waiting on customer" ticks stay. A proof with any tick can be saved as a draft but can't have its PDF made.
- The spec is saved in the prototype's own format (`{v:1, size, fields, checks}` plus the new fields), so a spec
  file saved from the prototype can be opened with **Open spec file**.
- **Inlay drawing:** the label preview shows the inlay's antenna behind the print, at the inlay's position for
  that size. An **Inlays** list (in Settings) holds each inlay's name, the size it pairs with and its drawing
  (SVG or PNG upload). It starts with the six inlays from the prototype. EOS-241's drawing is taken from the MCC
  sample, where it is vector art. An inlay with no drawing yet shows a plain outline.
- **Size arrows:** width above the label and height to its right, each in inches and millimetres.

The PDF, in the MCC layout (measured from `MCC Central Proof (UPC 719195001340)`):
- One US Letter page (8.5 x 11 in) with 0.4 in margins, filled across its width. It was 5.75 x 5.5 in at first.
- A grey bar across the top: "RFID Tag: EOS 241".
- The label drawing, centred, with the antenna behind the print and the size arrows.
- One line in bold italic capitals: "TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL. TAG ORIENTATION MAY
  VARY." The "customer will need to test samples" line is left out.
- The field list, labels right-aligned: Customer, UPC Number, Datamatrix Number, Data Format, Company Prefix, Item
  Reference, Initial Serial No, EPC Hex Value, Locking Status, Filter Value. For a Non-UPC label the UPC row reads
  "Item". For schemes other than SGTIN, the rows are that scheme's own parts.
- A grey rule at the bottom, and under it one small grey line with the proof number and version. Nothing else
  internal.
- **Make PDF** writes the proof page to a temporary file and turns it into a PDF with `rollprint.to_pdf`. The file
  goes in the customer's folder under the proofs root as `<Customer> - <PF number> - <date>.pdf`, the old
  registry's file name. A customer who already has proofs keeps the folder their newest proof uses.
- When a version becomes Superseded, its PDF moves to `_Superseded_Proofs\<PF number>\`, as the old registry
  did. This applies only to PDFs Job Manager made. If the move fails, the file stays and the log says so.
- If no browser is found or the PDF fails, the draft stays saved and the message says what to do. The uploaded-PDF
  route still works.
- Fonts: the engine draws in Helvetica or Arial. The host PC must have the fonts the labels print in.

## Stage 3: jobs use it
- When a job is made, the proof is looked up in Job Manager's own tables, not the workbook. A job with a UPC is
  matched by UPC, as now.
- Customer names in the old registry often differ from Job Manager's (71 of 170 match), and Non-UPC items are free
  text ("Stock 3x1"), so a job with no UPC is not matched by guessing. The New Job form offers **Choose proof**: a
  picker that searches all proofs and lists the job's customer first. The choice is remembered for that customer
  and part number, so the next job with the same customer and part number finds the proof by itself.
- The New Job form shows the proof it found and its state.
- The newest approved version's PDF is copied into the job's Proof folder and printed, as now.
- **A proof under revision:** if the proof has an approved version and a newer one awaiting approval, the job
  uses the approved one. The New Job form warns that a newer version is waiting on approval.
- `jobs.proof_status` gains `unapproved` (a proof exists but no version is approved) and `revising` (the job used
  an approved version while a newer one waited). The job keeps the version it used, so the job pane links to it.
- Needs attention: the No proof line's button becomes **Make proof**, which opens the builder filled in from the
  job (customer, UPC, description, size, inlay, first serial). A job whose proof is unapproved gets the line
  "Proof not approved yet" with the button **Open proof**. A `revising` job gets "A newer proof version is
  waiting on approval" with **Open proof**; once that version is approved the button becomes **Get approved
  proof**, and using it clears the line.
- A job keeps the version it was made with. If a newer approved version appears later, or the job's proof is
  approved after the job was made, nothing is copied by itself. The job pane says so and offers **Get approved
  proof**, which copies that version into the job's Proof folder and prints it.
- `proofs.find` and the workbook lookup are removed once this stage ships. The ribbon colour check
  (`proofs.print_color`) keeps working: for proofs made in the builder it reads the spec's print colour.

## Testing
- pytest: import (master rows, revisions, run twice), search and filters, versions and states, approve and undo,
  the log, export columns, serving only saved paths, Make PDF with a stand-in for the browser, superseding, and
  the stage 3 lookup for UPC and Non-UPC jobs.
- `node --test`: the engine cases above. The engine measures text with the browser; under `node` it gets a
  stand-in measurer, so the reference drawings guard layout logic and the browser check guards real font fit.
- A browser check in the sandbox (`encoding-floor-sandbox` skill): the library, the three builder steps, a PDF
  made with the sandbox's browser and compared by eye with the MCC sample, light and dark.
- Demo data: `mock_demo/seed_demo.py` adds a few proofs in each state.

## Build order
Three stages, each its own plan, branch and pull request: library, then builder, then jobs.

## Decided with the team
- Job Manager owns the registry. The builder is slimmed first and built natively. The host browser makes the PDF.
- A finished PDF is fine. No test-samples line. Size arrows and inlay drawings are in. Locking status is entered
  by the encoder.
- A job made while a proof is under revision uses the last approved version, with a warning.
- Print colour is asked for in the builder and kept internal.

## Calls I made
- Imported proofs count as Approved, marked "from the old registry".
- The "tag placement" line stays on the PDF because the antenna is drawn. Only the test-samples line goes.
- One small line with the proof number and version sits at the foot of the PDF, so a printout can be traced.
- Superseded PDFs made by Job Manager move to `_Superseded_Proofs`, matching the old registry's habit.
- Export is a download. The workbook on `Z:` is never overwritten, so the coworker's lookup app goes stale after
  the import. The Proofs page replaces it.
- Locking status has no default.
- Every version gets its own `PF-` number, made up by Job Manager, not taken from the file's checksum.
- Jobs with no UPC get their proof from a picker, and the choice is remembered per customer and part number.
- A job never has its proof swapped by itself. **Get approved proof** on the job does it when someone asks.
- The MCC sample PDF and the registry workbook hold customer data and are not added to the repo.

## Built differently in stage 2
- A missing number of labels is a reminder. It does not stop the PDF.
- UPC-A codes show as "UPC Number" on the proof, EAN-13 as "EAN Number", and other data formats show their own parts.
- A new proof starts on size L, not S.
- Picking a layout from the spec sheet puts items back in their usual places.
- There is no SAMPLE mark on the label. Make PDF still refuses while anything on the label is a placeholder, and says what.
- Edit details also corrects an open draft, and Revise starts with the proof's current details.
- Saving a new label for an item that already has a proof offers to make it that proof's next version.
- All six antennas come from Tageos's datasheets, EOS-241 too (not the MCC sample). EOS-430 is the M730 version.
  EOS-261-M730 is 21 mm tall as Tageos draws it; the datasheet's text says 20. The files are in `static/proofs/inlays/`. A drawing with a size in mm is shown at that size.
- The spec sheet shows each size's antenna too.
- The label preview is always twice its real size. There are no size buttons.
- Drawing on the label is its own file, `static/proofs/label-editor.js`.
- `rollprint.to_pdf` now waits for the finished PDF and closes the browser itself. On some PCs Edge restarts itself, and
  the old code gave up before the PDF existed. Roll sheets use the same code.

## Left to the builder
- Table and column names, and how the page code is split into files and loaded.
- Whether the builder is a view in the main page or its own page, as long as the sidebar and styling match.
- The pane's exact layout, and the wording of messages.
- How the inlay's position within each size is stored.
