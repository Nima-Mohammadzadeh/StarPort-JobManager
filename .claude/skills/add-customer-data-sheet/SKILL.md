---
name: add-customer-data-sheet
description: Use when a new customer (or a new data type for an existing customer) needs its own RFID data sheet in Job Manager, with serial numbers that continue across orders, like CDO, Venture Research or Excelta. Triggers include "add customer X", "onboard a new customer", "new data sheet", "their serials keep counting up", "they send us a sheet every order", "like Venture's sheet", or a customer proof / old spreadsheet with Serial and EPC columns.
---

# Add a customer data sheet

## Why this needs care

A customer data sheet gives every label a number from one running series that belongs to the customer,
not to a job. **A number must never be issued twice.** A repeat puts two identical EPCs in the field, and
nothing in the app can detect it afterwards. The series start, the EPC format and the scan lookup are all
easy to get subtly wrong while every test stays green.

The supported pattern is the **sequential sheet**: one decimal counter, written into fixed-width columns,
EPC built from it. CDO, Venture Research and Excelta are the working examples. Read Excelta's code
(`jobmanager/output/generators.py`, search `EXCELTA`) before starting: it is the most recent and the cleanest.

## Step 0: The customer's encoding scheme doc

Every customer with a data sheet has a scheme doc: `docs/encoding-schemes/<Customer> - Encoding Scheme.docx`
(exact customer name, as in the intake table below). It is what the floor uses, and it is the analysis
the intake table is filled from.

- **Doc exists:** read it (the docx skill can extract its text). Use its scheme summary, field table and
  database check to fill the intake table, then still check the new sample file against it: a
  customer's format can drift between orders. If they differ, stop and ask which is right.
- **No doc:** use the **customer-encoding-scheme-doc** skill on the customer's sample file to write it,
  and save it to `docs/encoding-schemes/` (that path replaces the "encoding-docs folder" the doc skill
  mentions). Its every-row check (prefix, widths, gaps, duplicates, Excel traps) is how you fill the
  intake table.
- **No sample file:** neither can be done. Stop and ask for the file (see Step 1).

The doc's **Open questions** section and the intake table's empty rows are the same list: ask them together.
Once they're answered, update the doc so it matches what was built, and commit it in the same PR as the
data sheet. Add or update its row in `docs/encoding-schemes/README.md`.

## Step 1: Fill in the intake sheet before writing any code

Copy this table into your reply and fill every row from the customer's real files or the requester.
**Any row you cannot fill from a source: stop, ask the requester, and write no code until it's answered.**
Do not add placeholder values, "not set yet" switches or new features to work around a missing fact.

| Fact | Value | Source (file, row, or who said it) |
|---|---|---|
| Customer name, exactly as in the Z: drive customer folder and `jobmanager/lists.py` | | |
| Sample sheet or proof: the real file they sent (path) | | |
| Column headers, exact text and order | | |
| Each column: how it's built from the serial (copy the old Excel formula if there is one) | | |
| Each column's cell type in their file (number, or text with leading zeros) | | |
| EPC: length, characters (hex only?), upper case? | | |
| Serial width (digits) and so the largest serial (`max`) | | |
| **Last serial ever used**, on any old spreadsheet, proof or sample. `first` = last + 1 | | |
| Does any other customer or old system share this series? | | |

How to get them:
- The **last serial used** comes from the customer's last sheet or proof, never from a guess or from
  "start at 1". If they've ever run labels on an old spreadsheet, those numbers are on tags in the field.
  A proof's serials count as used (Excelta's proof used 00015034, so `first` is 15,035).
- Show the filled table to the requester and get a yes before coding. They know the customer; you don't.

## Step 2: Check it fits the sequential pattern

All must be true. If any is false, **stop and explain** what doesn't fit; it needs a design decision, not
this checklist.

- [ ] One counter goes up by 1 per label, and every column is a pure function of it.
- [ ] The EPC is fixed width, upper-case hex, and **sorting EPCs as text sorts them by serial**
      (fixed prefix + zero-padded counter + fixed suffix is fine). The roll lookup compares
      `epc_start <= tag <= epc_end` as strings.
- [ ] The EPC is 24 characters, or exactly 8 like CDO. Any other length needs a new route in `_lookup`.
- [ ] The EPC is hex, not plain ASCII text (BarTender Text mode). Text EPCs are not supported by the lookup.
- [ ] If the EPC starts with `30` (the SGTIN-96 header our UPC jobs use), run `decode_epc` on the first and
      last EPC. If they decode as SGTINs, tell the requester: those tags look like real GTINs in the field.
      The customer must confirm the prefix is theirs to use before you build it.
- [ ] It is not random (GO2 style). `_generate_data_files` in `app.py` writes **any unrecognised
      non-sequential sheet as GO2**, so a random scheme needs its own generator.

## Step 3: Make the changes (one PR)

Use a sheet key `<short>_seq` (e.g. `excelta_seq`). Every item is required.

| # | File | What to add |
|---|---|---|
| 1 | `jobmanager/output/generators.py` | Constants and `<x>_serial(n)`, `<x>_epc(n)`, `<x>_row(n)` next to Excelta's. `<x>_row` returns cells with the **same types as the customer's file** (int vs zero-padded str). |
| 2 | `jobmanager/output/generators.py` | `SEQ_FORMATS[<KEY>] = {"header": [...exact headers...], "row": <x>_row, "epc": <x>_epc}` |
| 3 | `jobmanager/output/generators.py` | `DATA_SHEETS[<KEY>] = {"customer": <exact name>, "label", "detail", "sequential": True, "epc_note"}` |
| 4 | `sheet_serials.py` | `SEQ_SHEETS["<key>"] = {"first": <last used + 1>, "max": <largest the width holds>, "limit": "..."}` with a comment saying where `first` came from (file and row). |
| 5 | `app.py` `_seq_serial` | A branch that reads the serial back out of the EPC. **Required** (the shared tests fail without it): the last line is Excelta's "last 8 digits" fallback, so a missing branch gives the right roll but the wrong label number and FIRST/LAST call-out. |
| 6 | `app.py` `_lookup` | Only if the EPC starts with `30` or isn't 8/24 long: route tags that start with **this sheet's fixed prefix** to `_lookup_sequential` before the SGTIN decode. Match on the prefix only; do not move the sequential lookup ahead of SGTIN for every tag. |
| 7 | `jobmanager/lists.py` | The customer name, in alphabetical place, if not already there. |
| 8 | `README.md` | A "<Customer> data sheet" bullet after Excelta's: columns, how each is built, `<key>`, where the first number comes from, the limit. |
| 9 | `CHANGELOG.md` | One line under **Unreleased → Added**. Do not bump the version (see CLAUDE.md). |
| 10 | `docs/encoding-schemes/<Customer> - Encoding Scheme.docx` | New or updated in Step 0, matching what was built (first serial, columns, cell types). The README bullet names it. |

The New job form, data sheet picker, roll sheets, additions and backups all read `DATA_SHEETS`,
`SEQ_FORMATS` and `SEQ_SHEETS`; they need no change. Don't edit `templates/index.html` for a new sheet.

## Step 4: Tests

**Shared tests, automatic.** `tests/test_seq_sheet_contract.py` runs these checks for every key in
`SEQ_SHEET_KEYS`, so the new sheet gets them as soon as items 2 and 3 are in:
- EPC is fixed width, upper-case hex, and sorts like the serial
- Serial reads back out of the EPC at `first` and `max` (catches a missing item 5)
- Job, data sheet and rolls agree row for row
- Next job continues and never repeats; concurrent jobs get distinct numbers
- Failed job and failed **addition** leave a gap, never a repeat
- Series survives losing the database and the sheet log
- Stops at `max`; only its own customer can use it; listed in `/api/meta`
- **Add data to a job** continues the series with matching rows and rolls
- **Scan lookup** finds the roll, label number and FIRST/LAST; an unissued tag is not found

Read their failures carefully: each one means the sheet breaks a rule every customer relies on. Never
skip a shared test for one sheet or loosen it; fix the sheet, or stop and ask.

**The customer's own file** `tests/test_<customer>.py` (copy `tests/test_excelta.py`):
- `test_row_matches_their_proof`: rows copied **from the customer's real file** (first and last row of
  the sample, values and types), compared to `<x>_row(n)`. This is the only test that proves the format
  is theirs and not just consistent with itself.
- Anything specific to this customer that the shared tests can't know (e.g. a barcode column's layout).

Also update `tests/test_cdo.py` `test_meta_lists_both_sheets`: add the key to the expected set.

Run `python -m pytest -q -n auto --basetemp=<scratch>` and `node --test tests/*.js`; both must pass, and the shared test file must
show the new key in its test names (`pytest -q tests/test_seq_sheet_contract.py -v | grep <key>`). To see
the New job form with the new sheet, use the **encoding-floor-sandbox** skill, never the live app.

## Step 5: Report

End with the filled intake table, the scheme doc (created, updated or unchanged, and its path), the files changed, test results, and anything the encoding team must
check on the first real job: read back the first tag of the first roll and compare it with row 1 of the
generated Data sheet.

## Red flags: stop if you catch yourself

| Thought | What to do |
|---|---|
| "No last serial was given, I'll start at 1 / leave it unset for now" | Ask. Write nothing until you have it. |
| "The job's on the press today, I'll guess and they can fix it" | A wrong start can't be fixed once tags ship. Ask. |
| "No sample file, but the description is clear enough" | Ask for the file or the last proof. The proof test and the scheme doc need real rows. |
| "The scheme doc exists, so I don't need to check the new file" | Check it. Formats drift between orders. |
| "I'll make the sequential lookup run first for all tags" | Route by this sheet's prefix only. |
| "The serial column looks like a number, I'll write an int" | Match the cell type in their file. Record it in the intake table. |
| "I'll also tidy up / add a UI switch / a new mode" | Out of scope. The checklist is the whole change. |
