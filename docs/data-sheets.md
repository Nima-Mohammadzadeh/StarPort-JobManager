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
