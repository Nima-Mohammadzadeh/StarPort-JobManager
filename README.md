# Job Manager 3.9.0 — encoding team edition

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
4. Double-click `run.bat`. It installs what the app needs (Flask, openpyxl, waitress, segno, pypdf) the first time.
5. In Settings, set the **Backup folder** on the share. It also turns on the serial journal.
   Backups run every 6 hours by default (adjustable). Each zip is a full snapshot and is only
   kept as a good backup if its serial history checks out. To restore, see `RESTORE.md`.

## Updating the app

Close the app, copy the new files over the existing Job Manager folder (including the `services`,
`routes`, `static` and `proof_library` folders), and start `run.bat`.
`local.db`, `serial_registry`, `config.ini` and `backups` are yours and are not part of the app files,
so they stay as they are. The first start after an update brings the database up to date by itself
(it prints `updated to version N`) and first saves a copy beside it, `local.db.before-vN-<date>`. To go back to
an older release, put its files back and rename that copy to `local.db`; anything entered since the update is not in it.

Job Manager never creates a database by itself. If it is started from a folder that has no database
(for example a new copy unzipped somewhere else), it stops and says so instead of quietly starting
a second, empty one. A database newer than the app is refused the same way.

## Moving from the stand-alone Proof Library (once)

Job Manager runs the Proof Library itself (the **Proofs** tab), so the old Proof Library install on the host
is no longer needed. After this version is running and the Proofs tab shows the registry:

1. Stop the old Proof Library host (close its window) and remove its shortcut or startup entry
   (`Launch_Proof_Library.bat`, "Start everything").
2. Point people's bookmarks from `http://<host>:8765` to `http://<host>:5050/proofs/`.
3. Leave `library_url` blank in `config.ini`.
4. **Keep `Z:\Proofs`.** The registry, PDFs, proofs on hold, saved label specs and job links all stay there and the
   Proofs tab uses them. Only the old program folder (for example `C:\Proof_Library`) can go; rename it first
   (e.g. `Proof_Library_old`) and delete it after a week of normal use.

## What it does

- **Jobs**: open jobs, search, status, roll progress, a reorderable **Priority** card and a recent activity feed.
- **New job**: Standard (UPC + serials) or **Special** (no UPC; nothing outside the normal process gets serials).
  Folder: `Customer\Label size\MM.DD.YY - <ticket>`.
- **One job per ticket**: a ticket that already has a job can't be reused (cancel the old job to redo it). The form
  warns as soon as the ticket is typed, and the server refuses a simultaneous duplicate.
- **Data sheets** (Special jobs, own customer only): GO2 (random EPC), CDO, Venture Research and Excelta get a data
  sheet written as values, with one never-repeating serial series per customer. Typing the customer selects it;
  **None** skips it. Layouts, start numbers and limits: [docs/data-sheets.md](docs/data-sheets.md).
- **Other customers' data sheets**: Tools > Customer data sheets sets up a new customer's sheet without code, and
  job > More > **Build roll tracker from data file** cuts a job's Data file into rolls. See
  [docs/data-sheets.md](docs/data-sheets.md).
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
- **Floor page (Zebra RFID handhelds)**: for encoders at `http://<host-ip>:5050/floor`, from its own QR sign
  (Settings, Tablets and handhelds, Print QR sign). Pull the trigger on a tag to open its roll with one big button
  for the next step; names come from the **Encoders** box in Settings. DataWedge setup and tuning:
  [docs/floor-page.md](docs/floor-page.md).
- **Tools**: roll tracker sheet, checklist, encoding database, roll tracker from a job's data file, serial lookup.
- **BarTender**: the template is copied into `Print\`. **Copy path** buttons on each job give the template and encoding
  database paths for BarTender's file box.
- **Templates**: Master Templates index, picked automatically by UPC.
  The Templates page lists customers on the left (taken from the "Customer - UPC" file names),
  shows each template's preview and last-modified date (read from the file on disk), and flags an
  older file when a newer one exists for the same customer and UPC or description. The preview is
  taken from the **Template pictures folder** (Settings, default
  `Z:\3 Encoding and Printing Files\Template Pictures`) when a picture there has the template's name;
  otherwise the picture saved inside the .btw when one can be found (`template_preview.py`). A picture
  added on the page (upload or Ctrl+V paste) overrides both. **Import pictures (zip)** adds many at once: each
  picture goes to the template with the same name (extension and case ignored); it shows what
  matched first and only replaces existing pictures if asked.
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
| `app.py` | Starts the server: registers the routes, updates the database, starts backups and syncs |
| `services/` | What the app does: jobs, rolls, serials, templates, backups (see `docs/architecture.md`) |
| `routes/` | The web API and pages, one file per area |
| `db.py` | The one way to open the app database (connections close themselves) |
| `job_build.py` | Remembers what a half-made job has taken so a failure is undone in one place |
| `migrations.py` | Database version and the numbered steps that update it, each run once |
| `serial_store.py` | Registry + database copy + journal, health, sync |
| `serial_registry.py` | Per-UPC registry files with locks |
| `generators.py` | EPC encoding, UPC checks, databases, roll plans, QC sheet |
| `checklist_generator.py` | Encoding checklist |
| `config.py`, `config.ini.example` | Paths and port |
| `safe.py` | Keeps file names inside their folder; turns caught errors into plain words |
| `lists.py` | Starter customer and label size lists |
| `help_pages.py`, `help_store.py`, `help/` | Help pages, What's new, team tips and page feedback |
| `templates/index.html` | The desktop interface (page layout) |
| `static/css/app.css`, `static/js/app.js` | The desktop interface's styles and script |
| `static/js/help_md.js` | The Help renderer, shared by the desktop and handheld Help |
| `templates/rewind.html` | The rewind operators' page (tablets, phones) |
| `templates/floor.html` | The encoders' page for Zebra RFID handhelds |
| `proofs.py` | Copies and prints a new job's approved proof; adds jobs to the Proof Library's job list |
| `proof_engine.py` | Runs the Proof Library inside Job Manager (the Proofs tab at `/proofs/`) and reports each job's proof |
| `proof_library/` | The Proof Library itself (HTML app in `app/web`, its Python host and the proof template) |
| `run.bat`, `run.sh` | Start the app |
| `new_install.bat` | Make the empty database for a brand-new install (once) |
| `import_old.py`, `.bat` | Bring data over from the old app |
| `seed_serials.py`, `.bat` | Find serials used before the app and reserve them |
| `backup.py` | Snapshot zips and their serial check |
| `restore_backup.py`, `.bat` | Emergency restore (see RESTORE.md) |
| `tests/` | Automated tests (`pip install pytest`, then `python -m pytest -q`) |
