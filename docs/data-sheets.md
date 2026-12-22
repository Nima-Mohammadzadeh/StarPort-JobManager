# Customer data sheets

Special jobs only, each for its own customer: typing a customer that has a sheet (any capitalization) switches
to Special and selects it. Everything is written as values, never formulas. **None** skips it.

- **GO2**: random EPC, `E2004` + 19 random hex digits, all unique, written to the job's Data folder (split by Qty per
  DB file if set). Each file is re-read and checked before the job is created so the prefix can't drift.
- **CDO**: `Serial` + `EPC` (the serial as 8 hex digits). First job starts at 3,768,677,565; stops at `FFFFFFFF`.
- **Venture Research**: `Prefix` + `Serial` + `EPC`. Prefix `34083328448A2E`, Serial 10 digits with leading zeros,
  EPC = prefix + serial (24 characters). First job starts at 380,021; stops at 9,999,999,999.
- **Excelta Corporation**: `leading | filler | serial | barcode hr | rfid & barcode`. Leading `2853`, filler
  `-0000-0000-0000-`, serial 8 digits with leading zeros, barcode hr `2853-0000-0000-0000-` + first 4 + `-` + last 4
  serial digits, rfid & barcode `2853` + 12 zeros + serial (24 characters). First job starts at 15,035; stops at 99,999,999.

CDO, Venture and Excelta each keep one running series per customer, so a number is never reused. It is recorded in
the database, `serial_registry/data_sheets/<name>_seq.txt` and `sheet_serial_journal.csv` in the backup folder; the next
number is past the highest of the three. A job that fails after taking numbers leaves a marked gap, never a repeat.

## Sheets set up in Tools

Tools > Customer data sheets sets up a sheet without code. Each column is one of:

- **Fixed text**: the same on every row.
- **Serial**: the number that counts up, in decimal or hex, with leading zeros up to the digits given.
- **Combine**: columns to its left joined, like `{Prefix}{Serial}`. `{Serial:first 4}` and `{Serial:last 4}` take part
  of one, like Excel's LEFT and RIGHT.

One column is the EPC. It must be 24 hex characters, not start with 30 (UPC tags do) and end with the full serial, so
scans, rolls and the printed sample check work. Every value is written as text, so leading zeros stay.

The **first serial** is the last number the customer ever used, plus 1. Take it from their last sheet or proof.
Numbers used before that sheet was set up here can't be checked by the app.

How repeats are prevented:

- The series is recorded in the same places as the built-in sheets and never goes back.
- One sheet in use per customer. A sheet whose EPCs could run into another sheet's, or GO2's, is refused.
- Once a job has used a sheet, its customer and how its EPC is built can't change, and it can't be deleted.
- **Retire** hides a sheet from New job and stops it giving out numbers, also to Add data. A new sheet with the same
  EPCs has to start after its last number.

Sheets are kept in the app database (table `custom_sheets`, made at the first start; the database version doesn't
change). Restoring a backup keeps the ones here now. One only the backup has comes back retired.

## Adding a data sheet to an existing job

Job > ⋯ > **Add data sheet** gives a job without a UPC its customer's sheet, built in or set up in Tools. The preview
shows the numbers, the rolls and the file. Confirming takes the next numbers, writes the data file and replaces the
roll tracker and roll sheet. Files already in the Data folder are never written over. Refused when the job has a UPC or
a data sheet, is archived, complete or cancelled, or has a started roll.

## What New job shows

Picking a customer with a sheet selects it and lists its columns: saved text such as a prefix, the next serial and the
next EPC. Nothing is typed again. A customer without one gets **Set up a data sheet**, which saves it for later jobs.
