# Database guide (roll tracking)

A job's labels are written into data files of at most **Qty/DB** records (`<UPC>_DB1.xlsx`, `<UPC>_DB2.xlsx`, and
`_ADD<n>` files for data added later). Rolls take records in order, so a roll either sits in one file or switches to
the next one part way through. `db_guide.py` works this out from the rolls; it never changes serials, rolls or files.

## What the encoder sees
- **Database card** above the rolls (and a box on the handheld roll card): one status, one sentence on what to do,
  and one tile per database (In use, Next, Later, Done or Missing, records left, rolls, copy the file path). More
  than six databases fold to the one in use and the next two; a missing one always shows.
- **Status**: Clear to print, Change soon (the next change is within one roll), Action needed (a switch inside a
  running roll isn't confirmed, or a roll was started without a confirmation), Stop (a data file is missing, the
  last file check found a mismatch, or a mismatch was reported and no file check has passed since).
- A line in the roll list above each roll where the database changes, naming every change in that roll.

## Confirmations (enforced by the server)
- Only for jobs with more than one data file.
- **Start or move a roll** onto a printer that hasn't confirmed that file for this job: `409 problem=db_change`
  until the request carries `db_ack=<file key>`. The next roll in the same file on the same printer doesn't ask.
- **Complete a roll that crosses into the next file**: `409 problem=db_switch` until `db_ack=[keys]` is sent or the
  switch was confirmed earlier (`POST /api/jobs/<id>/rolls/<n>/db-confirm {file_key}`).
- The office tools (bulk change, done through roll N) don't ask.

## Problems and history
- `POST /api/jobs/<id>/db-issues {issue, roll_number, count, note}`: partial, damaged, reprint, quantity, mismatch,
  other. Saved in `db_events`, as a roll note (important for quantity and mismatch) and in Activity.
- `POST /api/jobs/<id>/db-check`: reads each data file and compares the record count (and serials for UPC jobs)
  with the plan. Read only.
- `db_events` is made on first use and is inside the app database, so backups include it.

## For other screens
`GET /api/jobs/<id>` and `/api/rewind/jobs/<id>` carry `db_guide` (null for jobs without data files). Read
`clear` (false = don't offer job Complete), `status`, `action`, `switches`, `unconfirmed`, `problems`.
