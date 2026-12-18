# Job Manager 3.5.0 — encoding team edition

One host PC runs the app. Everyone else uses it in a browser at `http://<host-ip>:5050`.
The full guide (how it works, where everything is stored, how it compares with the old
app, and a test checklist) is the separate **Job Manager 3.0 documentation**.

## Start it

1. Copy this folder to the host PC, for example `C:\JobManager`.
2. Edit `config.ini` (created from `config.ini.example` on first start):
   - `z_drive_base` = the shared customer folder. Use the network path
     (`\\10.44.4.15\Starport Tech Shared Drive\3 Encoding and Printing Files\Customers Encoding Files`).
   - `database` and `serial_registry` blank = next to `app.py` on the host.
3. **New install only:** double-click `new_install.bat` once. It makes the empty database.
4. Double-click `run.bat`. It installs Flask, openpyxl and waitress the first time.
5. In Settings, set the **Backup folder** on the share. It also turns on the serial journal.
   Backups run every 6 hours by default (adjustable). Each zip is a full snapshot and is only
   kept as a good backup if its serial history checks out. To restore, see `RESTORE.md`.

## Updating the app

Close the app, copy the new files over the existing Job Manager folder, and start `run.bat`.
`local.db`, `serial_registry`, `config.ini` and `backups` are yours and are not part of the app files,
so they stay as they are. The first start after an update brings the database up to date by itself
(it prints `updated to version N`).

Job Manager never creates a database by itself. If it is started from a folder that has no database
(for example a new copy unzipped somewhere else), it stops and says so instead of quietly starting
a second, empty one. A database newer than the app is refused the same way.

## What it does

- **Jobs**: open jobs, search, status, roll progress, a reorderable **Priority** card and a recent activity feed.
- **New job**: Standard (UPC + serials) or **Special** (no UPC; nothing outside the normal process gets serials).
  Folder: `Customer\Label size\MM.DD.YY - <ticket>`.
- **One job per ticket**: a ticket that already has a job can't be reused (cancel the old job to redo it). The form
  warns as soon as the ticket is typed, and the server refuses a simultaneous duplicate.
- **Data sheets** (Special jobs, own customer only): typing a customer that has a sheet (any capitalization) switches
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
- **Add data to a job**: **Add data** on a standard, CDO or GO2 job (not archived) adds labels after the fact. The preview
  shows the new serial range, rolls and files before anything is taken. New serials are never reused (they may not sit
  next to the original range), rolls continue the numbering and files are named `_ADD<n>`; existing files and rolls
  never change. A completed job reopens. Each addition is stored in `job_additions`, which the serial safety nets,
  backups and the restore tool all read.
- **Proofs**: a new job with a UPC looks it up in the proof registry (`Proof_Registry.xlsx`, sheet Proof Registry,
  columns UPC / Item Number; path in `config.ini` under `[proofs]`), copies the approved PDF to the job's `Proof` folder,
  checks it against the registry's SHA-256 and prints it on the host PC's default printer. With several proofs, this
  customer's newest is used and a warning shows. No match, an unreachable `Z:` or a missing PDF only adds a warning.
  The registry is read-only. `auto_print = 0` copies without printing; `print_command` can name SumatraPDF.
- **Silent printing on the host PC**: when a job with rolls is created, the host turns the roll sheet into a PDF with Edge
  or Chrome (no window), saves it as `Print\Roll sheet.pdf`, prints it, then prints the proof. Nobody needs setup on their
  own PC. Printing uses SumatraPDF if installed, else Adobe Reader, else Windows Print, one sheet at a time in the
  background. A failed print is logged in the job's activity and never affects the job. `config.ini` `[printing]`
  `roll_sheet = browser` returns to each PC's own browser printing; it is also used if the host has neither Edge nor Chrome.
- **Roll tracking**: pick a roll; Complete, Left in progress (with a note), Reopen. The app asks who did it each time;
  nobody signs in.
- **Data and backups** (Settings, first panel): shows where each kind of data lives (app database, serial registry,
  serial journal, job folders, Master Templates, `config.ini`), whether it is reachable and whether backups cover it,
  with plain warnings (no backup, overdue, only on this PC, registry offline). Every backup is verified by opening its
  copy of the database; **Check the latest backup** repeats that on demand. With no backup folder set, backups go to
  `backups` next to the app; set a folder on the share for real protection (it also turns on the serial journal).
  A header warning shows whenever backups need attention.
- **Rewind page (Android tablets)**: for rewind operators at `http://<host-ip>:5050/rewind`, not in the desktop menu.
  They scan the QR sign (Settings, Rewind page, Print QR sign) and add it to the home screen. They pick an open job
  (new jobs appear within seconds), see every roll as on the printed sheet, and **scan a tag with the fob** (Serial Magic
  types it): the page jumps to that roll and shows its label, calling out FIRST and LAST. The job list search takes a
  scan too, and a **ticket number plus Enter** opens that job; the scan box inside a job takes a ticket as well.
  Read-only.
- **Floor page (Zebra RFID handhelds)**: for encoders at `http://<host-ip>:5050/floor`, opened from its own QR sign
  (Settings, Tablets and handhelds, Print QR sign). Names come from the **Encoders** box in Settings; an encoder picks
  their name once and it is recorded on every roll action.
  - Pull the trigger on any tag and its roll appears (job, roll, state, label number with FIRST or LAST) with one big
    button for the next step (**Start**, **Complete**, **Resume** or **Reopen**), plus Pause and Change printer.
    A new scan replaces the card. An unusable scan (unknown tag, two tags together) clears the card and shows red,
    so no button can act on the wrong roll.
  - **Browse jobs** is for when there is no tag. Scanning the traveler's barcode (job ticket) opens that job's rolls;
    this needs Barcode Input on in the DataWedge profile (Keystroke Output and Enter, as for tags).
  - A complete 24-character EPC submits by itself after 150 ms (Enter optional). One tag per pull; the same tag is ignored
    for 1.5 s (held trigger), a different tag is accepted at once. The gear icon opens a **Scan test** showing what the
    Zebra sent.
  - DataWedge profile: RFID Input on, memory bank **EPC** only, hex-to-ASCII off, RSSI off, trigger mode Immediate, short
    tag read duration; Keystroke Output on with a 50 ms inter-character delay (Append ENTER optional). If scans are refused
    or stack, tune `AUTO_MS`, `BURST_MS` and `COOLDOWN_MS` at the top of `templates/floor.html`.
- **Tools**: roll tracker sheet, checklist, encoding database, serial lookup.
- **BarTender**: the template is copied into `Print\`. **Copy path** buttons on each job give the template and encoding
  database paths for BarTender's file box.
- **Templates**: Master Templates index, picked automatically by UPC.

## Serial numbers, in short

Every range is kept in three places: the **registry** (`serial_registry\<UPC>.txt`),
a copy in the **app database**, and the **journal** in the backup folder. The next serial
is past the highest end in any of them, so one lost or rolled-back record can't cause
reuse. If the registry can't be reached, a job only gets serials after someone confirms
the start serial; the range is written to the registry when it is back, and any overlap
is flagged as a conflict.

## Files

| File | Purpose |
|---|---|
| `app.py` | Server and API |
| `db.py` | The one way to open the app database (connections close themselves) |
| `job_build.py` | Remembers what a half-made job has taken so a failure is undone in one place |
| `migrations.py` | Database version and the numbered steps that update it, each run once |
| `serial_store.py` | Registry + database copy + journal, health, sync |
| `serial_registry.py` | Per-UPC registry files with locks |
| `generators.py` | EPC encoding, UPC checks, databases, roll plans, QC sheet |
| `checklist_generator.py` | Encoding checklist |
| `config.py`, `config.ini.example` | Paths and port |
| `lists.py` | Starter customer and label size lists |
| `templates/index.html` | The desktop interface |
| `templates/rewind.html` | The rewind operators' page (tablets, phones) |
| `templates/floor.html` | The encoders' page for Zebra RFID handhelds |
| `run.bat`, `run.sh` | Start the app |
| `new_install.bat` | Make the empty database for a brand-new install (once) |
| `import_old.py`, `.bat` | Bring data over from the old app |
| `seed_serials.py`, `.bat` | Find serials used before the app and reserve them |
| `backup.py` | Snapshot zips and their serial check |
| `restore_backup.py`, `.bat` | Emergency restore (see RESTORE.md) |
| `tests/` | Automated tests (`pip install pytest`, then `python -m pytest -q`) |
