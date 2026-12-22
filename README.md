# Job Manager 3.11.0 — encoding team edition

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

1. Put the new version's zip in `3 Encoding and Printing Files\Operations\Updates` on the share. GitHub's
   **Download ZIP** of the release works as it is. It must have a higher version number than the one installed.
2. Within a minute, everyone's screen shows **Update required** with what's new.
3. On the host PC, open `update.bat` and answer **Y**. It closes the app when it is idle, saves a copy of the current
   version and the database in `update_backups`, installs the new files, starts the app and checks that it runs.
   If anything fails, the old version is put back.

`update.bat` keeps watching the folder while its window is open. To have it always on, put a shortcut to it in the host
PC's Startup folder (`shell:startup`). `config.ini` `[updates]` `folder` can name another folder. Anyone who can write to
that folder can change the app, so keep it limited to the people who release updates.

**First time only** (3.11.0 and older): copy `update.bat`, `updater.py` and `updates.py` into the Job Manager folder. That
version can't close by itself, so the updater asks you to close its window.

By hand, if ever needed: close the app, copy the new files over the existing Job Manager folder, and start `run.bat`.
`local.db`, `serial_registry`, `config.ini` and `backups` are never part of the app files, so they stay as they are. The
first start after an update brings the database up to date by itself (it prints `updated to version N`).

Job Manager never creates a database by itself. If it is started from a folder that has no database
(for example a new copy unzipped somewhere else), it stops and says so instead of quietly starting
a second, empty one. A database newer than the app is refused the same way.

## What it does

- **Jobs**: open jobs, search, status, roll progress, a reorderable **Priority** card and a recent activity feed.
- **New job**: Standard (UPC + serials) or **Special** (no UPC; nothing outside the normal process gets serials).
  Folder: `Customer\Label size\MM.DD.YY - <ticket>`.
- **One job per ticket**: a ticket that already has a job can't be reused (cancel the old job to redo it). The form
  warns as soon as the ticket is typed, and the server refuses a simultaneous duplicate.
- **Data sheets** (Special jobs, own customer only): GO2 (random EPC), CDO, Venture Research and Excelta get a data
  sheet written as values, with one never-repeating serial series per customer. Typing the customer selects it;
  **None** skips it. Layouts, start numbers and limits: [docs/data-sheets.md](docs/data-sheets.md).
- **Other customers' data sheets**: set up in Tools > Customer data sheets, no code needed. See
  [docs/data-sheets.md](docs/data-sheets.md#sheets-set-up-in-tools).
- **Add data to a job**: **Add data** on a standard, CDO or GO2 job (not archived) adds labels after the fact. The preview
  shows the new serial range, rolls and files before anything is taken. New serials are never reused (they may not sit
  next to the original range), rolls continue the numbering and files are named `_ADD<n>`; existing files and rolls
  never change. A completed job reopens. Each addition is stored in `job_additions`, which the serial safety nets,
  backups and the restore tool all read.
- **Proofs**: a new job with a UPC looks for its approved proof on the Proofs screen, and in the proof registry (`Proof_Registry.xlsx`,
  sheet Proof Registry, path in `config.ini` under `[proofs]`) for proofs that were never imported. It copies the PDF to the
  job's `Proof` folder, checks it against the saved SHA-256 and prints it on the host PC's default printer. With several proofs,
  this customer's newest is used and a warning shows. A job made before its proof is approved is listed in Needs attention,
  with **Get approved proof** once it is. Each job remembers the version it got: if a newer one is approved, or the approval is
  undone, or it is for another customer, UPC, size or inlay than the job, open jobs show a warning, and one that hasn't started can't start until someone gets the new proof or keeps the old one.
  No match, an unreachable `Z:` or a missing PDF only adds a warning.
  An approved proof is good for two years from its artwork date, or from the approval if that is earlier (`proof_renewals.py`);
  the Follow-ups tab lists what needs renewing. The check warns, it doesn't stop a job.
  A job with no UPC uses the proof a person chose for it (`jobs.proof_id`, `proof_jobs.py`), offered again for that customer and item code.
  The New PDFs tab lists files in the customer folders under `[proofs] folder` that aren't on the Proofs screen (`proof_files.py`). It only reads them;
  filing saves Job Manager's own copy.
  The registry is read-only. `auto_print = 0` copies without printing; `print_command` can name SumatraPDF.
- **Template pictures**: read from the Template Pictures folder beside Master Templates (same subfolders and names, set in Settings).
  With BarTender Automation or Enterprise on the host PC, Job Manager can make missing ones: 300 dpi, database use off, nothing
  printed, templates never saved. The first one builds `bartender/template_picture.cs` with the compiler that comes with Windows.
- **Label fonts**: the proof builder offers Bogle, Bogle Bold and Bogle Black when `Bogle-Regular.otf`, `Bogle-Bold.otf` and
  `Bogle-Black.otf` are in a `label_fonts` folder next to `app.py` on the host PC. Bogle is licensed, so the files are never in
  the repo or in backups: keep a copy, and add the folder again on a new PC.
- **Silent printing on the host PC**: when a job with rolls is created, the host turns the roll sheet into a PDF with Edge
  or Chrome (no window), saves it as `Print\Roll sheet.pdf`, prints it, then prints the proof. Nobody needs setup on their
  own PC. Printing uses SumatraPDF if installed, else Adobe Reader, else Windows Print, one sheet at a time in the
  background. A failed print is logged in the job's activity and never affects the job. `config.ini` `[printing]`
  `roll_sheet = browser` returns to each PC's own browser printing; it is also used if the host has neither Edge nor Chrome.
- **Roll tracking**: pick a roll; Complete, In progress (stopped partway, with a note), Reopen. The app asks who did it each time;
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
- **Floor page (Zebra RFID handhelds)**: for encoders at `http://<host-ip>:5050/floor`, from its own QR sign
  (Settings, Tablets and handhelds, Print QR sign). Pull the trigger on a tag to open its roll with one big button
  for the next step; names come from the **Encoders** box in Settings. DataWedge setup and tuning:
  [docs/floor-page.md](docs/floor-page.md).
- **Tools**: roll tracker sheet, checklist, encoding database, roll tracker from a job's data file, serial lookup, ribbon
  inventory and a suggestions box. Ribbon counts and suggestions are kept in the app database, so they are in every backup.
- **BarTender**: the template is copied into `Print\`. **Copy path** buttons on each job give the template and encoding
  database paths for BarTender's file box.
- **Templates**: Master Templates index, picked automatically by UPC.
- **Help**: short how-tos for each screen and fixes for common problems, searchable. See [Updating the Help pages](#updating-the-help-pages).

## Updating the Help pages

The pages are `help/app/guide.md` (how each screen works) and `help/app/jm.md` (problems and fixes). Each `### `
heading is a page; end it with `{#short-id}` to give it a fixed address like `#help/jm/short-id`. The app picks up
changes without a restart.

What's new is read from `CHANGELOG.md` (the last 8 versions). Team tips, their photos and the "Did this page
help?" answers are kept in the app database, so they are in every backup.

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
| `template_pictures.py`, `bartender/` | Template pictures, and the small program that has BarTender make them |
| `generators.py` | EPC encoding, UPC checks, databases, roll plans, QC sheet |
| `checklist_generator.py` | Encoding checklist |
| `config.py`, `config.ini.example` | Paths and port |
| `lists.py` | Starter customer and label size lists |
| `help_pages.py`, `help_store.py`, `help/` | Help pages, What's new, team tips and page feedback |
| `templates/index.html` | The desktop interface |
| `templates/rewind.html` | The rewind operators' page (tablets, phones) |
| `templates/floor.html` | The encoders' page for Zebra RFID handhelds |
| `run.bat`, `run.sh` | Start the app |
| `update.bat`, `updater.py` | Install a new version from the Updates folder |
| `updates.py` | Finds the newest version in the Updates folder (used by the alert and the updater) |
| `new_install.bat` | Make the empty database for a brand-new install (once) |
| `import_old.py`, `.bat` | Bring data over from the old app |
| `seed_serials.py`, `.bat` | Find serials used before the app and reserve them |
| `backup.py` | Snapshot zips and their serial check |
| `restore_backup.py`, `.bat` | Emergency restore (see RESTORE.md) |
| `tests/` | Automated tests (`pip install pytest`, then `python -m pytest -q`) |
