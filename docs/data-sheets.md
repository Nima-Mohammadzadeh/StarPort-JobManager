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

Tools > Customer data sheets sets up a sheet without code. Columns are *fixed text*, *serial* (counts up; digits to pad
to, decimal or hex) or *combine* (columns to its left joined, e.g. `{Prefix}{Serial}`, with `{Serial:first 4}` /
`{Serial:last 4}` like Excel's LEFT/RIGHT). Pick which column is the EPC and the first serial; a live preview shows the
first rows. Saved sheets behave like the built-in ones (own running series recorded in the same three places, never
repeated, Add data, roll ranges). One active sheet per customer; a sheet jobs have used can't be deleted, only retired
(hidden from New job). Stored in the `custom_sheets` table.

## Roll tracker from a data file

Job > More > Build roll tracker from data file reads the file(s) in the job's Data folder (xlsx or csv, upload from the
dialog), cuts the rows into rolls of *labels per roll*, and takes each roll's first/last EPC (and serial, if the file has
a numeric serial column) from the rows. Preview first; it warns when the row count differs from the job, or EPCs repeat
or are blank. Refused once any roll has been started.
