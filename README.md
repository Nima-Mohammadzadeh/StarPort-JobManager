# Job Manager 3.4 — encoding team edition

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

## Moving from the stand-alone Proof Library (once)

Job Manager 3.4 runs the Proof Library itself (the **Proofs** tab), so the old Proof Library install on the host
is no longer needed. After this version is running and the Proofs tab shows the registry:

1. Stop the old Proof Library host (close its window) and remove its shortcut or startup entry
   (`Launch_Proof_Library.bat`, "Start everything").
2. Point people's bookmarks from `http://<host>:8765` to `http://<host>:5050/proofs/`.
3. Leave `library_url` blank in `config.ini`.
4. **Keep `Z:\Proofs`.** The registry, PDFs, proofs on hold, saved label specs and job links all stay there and the
   Proofs tab uses them. Only the old program folder (for example `C:\Proof_Library`) can go; rename it first
   (e.g. `Proof_Library_old`) and delete it after a week of normal use.

## What it does

- **Jobs**: open jobs, search, status, roll progress, a **Priority** card you can
  reorder, and a recent activity feed.
- **New job**: Standard (UPC + serials) or **Special** (no UPC, nothing outside the
  normal process gets serials). Folder: `Customer\Label size\MM.DD.YY - <ticket>`.
- **GO2 data sheet** (customer GO2 only): typing the customer as GO2 (any capitalization) switches
  New job to Special and selects the **random EPC** data sheet: `E2004` + 19 random hex digits, all
  unique, written into the job's Data folder (split by Qty per DB file if set). Values only, never
  formulas, and every file is re-read and checked before the job is created, so the prefix can't
  drift (the old sheet counted up to `E2005`, `E2006`... after row 100,000). Choose **None** to skip it.
- **CDO data sheet** (customer CDO only): `Serial` + `EPC`, where EPC is the serial as 8 hex digits (the old
  `=DEC2HEX(serial,8)` sheet, written as values). One running series for the customer: the first job starts
  at 3,768,677,565 (the sample sheet ended at 3,768,677,564) and every job after continues where the last
  ended, so a number is never used twice. The series is kept in the database, `serial_registry/data_sheets/cdo_seq.txt`
  and `sheet_serial_journal.csv` in the backup folder; the next number is past the highest of the three. A job
  that fails after taking numbers leaves a marked gap, never a repeat. It stops at `FFFFFFFF`.
- **Venture Research data sheet** (customer Venture Research only): `Prefix` + `Serial` + `EPC`, the same columns as the
  last sheet we ran. Prefix is always `34083328448A2E`, Serial is 10 digits with leading zeros, EPC is prefix + serial
  (24 characters, written as values, not the old `=A&B` formula). One running series like CDO, kept in the same three
  places (`venture_seq`). The last sheet ended at `0000380020`, so the first job starts at 380,021. It stops at 9,999,999,999.
- **Excelta Corporation data sheet** (customer Excelta Corporation only): `leading | filler | serial | barcode hr | rfid & barcode`,
  the layout of their proof. Leading is `2853`, filler `-0000-0000-0000-`, serial is 8 digits with leading zeros,
  barcode hr is `2853-0000-0000-0000-` + first 4 + `-` + last 4 serial digits, and rfid & barcode is `2853` + 12 zeros + serial
  (24 characters). Written as values, not the old formulas. One running series (`excelta_seq`), recorded like CDO and
  Venture, never repeated, and a job that fails leaves a marked gap. The proof used serial 00015034, so the first job
  starts at 15,035. It stops at 99,999,999.
- **Picking a sheet**: the Customer data sheet box always shows on Special jobs. Typing a customer that has a sheet
  (GO2, CDO, any capitalization) switches to Special and selects it; a sheet only works for its own customer.
- **One job per ticket**: a ticket that already has a job can't be used again (cancel
  the old job first to redo it). The form warns as soon as the ticket is typed, and
  the server refuses even if two people enter it at the same instant.
- **Data and backups** (Settings, first panel): lists where each kind of data lives (app
  database, serial registry, serial journal, job folders, Master Templates, config.ini), whether it
  can be reached, and whether the backups cover it, with plain warnings: no backup, backup
  overdue, backups only on this PC, serial registry offline. Every backup (database,
  registry, previews, config.ini) is checked by opening its copy of the database, and **Check the
  latest backup** repeats that on demand. With no backup folder set, backups go to a `backups`
  folder next to the app; set a folder on the share for real protection (it also turns on the
  serial journal). A header warning appears whenever backups need attention.
- **Rewind page (Android tablets)**: a separate page just for the rewind operators, at
  `http://<host-ip>:5050/rewind`. It isn't in the desktop menu; they open it by scanning
  the QR sign (Settings, Rewind page, Print QR sign) and add it to the home screen.
  They pick a job from the open jobs in encoding (new jobs appear by themselves within
  seconds), see every roll as on the printed sheet, and **scan a tag with the fob**:
  Serial Magic types it in and the page jumps to that roll and shows which label it is,
  calling out the FIRST and LAST tag. The job list's search box also takes a scan, and a **ticket number typed there
  and Enter** opens that job (typing without Enter just filters the list); the scan box inside a job takes a ticket too.
  Lookups are read-only.
- **Floor page (Zebra RFID handhelds)**: a page for encoders at `http://<host-ip>:5050/floor`, opened from its
  own QR sign (Settings, Tablets and handhelds, Print QR sign). Scanning is the front door: pull the trigger on any
  tag and its roll appears on the home screen at once (job, roll, state, label number with FIRST or LAST), with one
  big button for the next step (**Start**, **Complete**, **Resume** or **Reopen**) and Pause and Change printer
  beneath. Scan another tag and the card is replaced. A scan the page cannot use (unknown tag, two tags together)
  clears the card and shows a red message, so no button can act on the wrong roll. **Browse jobs** is there for the
  rare time there is no tag to hand. **Scan the traveler's barcode** (the job ticket) and the page opens that job's
  rolls; for this, Barcode Input must be on in the Zebra's DataWedge profile (with Keystroke Output and Enter, as for tags). Names come from the **Encoders** box in Settings; an encoder picks theirs once and
  it is recorded on every roll action. **Auto-submit:** a complete 24-character EPC goes through by itself after
  150 ms, so Enter is optional (if the Zebra sends it, it still works). Only one tag is used per pull; the same tag
  is ignored for 1.5 s after use (a held trigger) but a different tag is accepted at once. The gear icon opens a
  **Scan test** that shows exactly what the Zebra sent. Zebra setup (DataWedge profile): RFID Input on, memory bank
  **EPC** only, hex-to-ASCII off, RSSI off, trigger mode Immediate, a short tag read duration; Keystroke Output on
  with a 50 ms inter-character delay (Append ENTER is optional). Tune `AUTO_MS`, `BURST_MS` and `COOLDOWN_MS` at the
  top of `templates/floor.html` if scans are refused or stack.
- **Add data to a job**: if a job needs more labels after it was made, open it and choose **Add data**
  (standard, CDO and GO2 jobs; not archived ones). The preview shows the new serial range, rolls and files
  before anything is taken. The extra labels get new serials that are never reused (they may not sit next
  to the original range), new rolls that continue the numbering, and new `_ADD<n>` data files; existing
  files and rolls are never changed. A completed job reopens. The job's own quantity and start serial stay
  as ordered; each addition is kept in the `job_additions` table, which the serial safety nets, backups
  and the restore tool all read.
- **Proofs come with the job**: a new job with a UPC looks the UPC up in the proof registry (`Proof_Registry.xlsx`,
  sheet Proof Registry, column UPC / Item Number; path set in `config.ini` under `[proofs]`), copies the approved
  PDF into the job's `Proof` folder, checks the copy against the registry's SHA-256, and prints it on the **host PC's**
  default printer. If the UPC has several proofs, this customer's newest is used and the job shows a warning. No match,
  an unreachable `Z:` or a missing PDF never stops a job; it just adds a warning. The registry is only read, never changed.
  `auto_print = 0` copies without printing; `print_command` can name SumatraPDF for a silent print.
- **Proofs tab (the Proof Library, built in)**: the Proof Library now runs inside Job Manager. The **Proofs** button in the
  side menu shows it at `http://<host>:5050/proofs/`: find a proof (scan a UPC, customer, job or ticket number, label
  size), build a proof in the Label Spec Builder, and, after the Admin sign-in, proofs on hold, new PDFs, follow-ups and
  reports. Nothing else has to be started: `run.bat` starts it, on a private port only this PC can reach, and Job Manager
  passes `/proofs/` through to it. It reads `Proof_Registry.xlsx` and the proof folder (`proof_root`, default
  `Z:\Proofs`) and never stops Job Manager: if the folder can't be reached the tab says so. The admin sign-in is the
  temporary **Admin / ADMIN1234** until `admin_password` (12+ characters) is set under `[proofs]`. `library = off` turns the
  tab off. The Proof Library's code is in `proof_library/` (see `proof_library/README.md`).
- **Each job shows its proof**: the job drawer has a **Proof** line, live from the Proofs tab: *Approved proof on file*
  (with its Proof ID and renewal status), *Proof on hold* (sent from the builder, waiting for an admin to publish it) or
  *No approved proof yet*. **Open in Proofs** opens the Proofs tab at that job; with no proof, **Build a proof for this
  job** opens the Label Spec Builder already filled in with the job's customer, UPC, label size and item. When an admin
  publishes the proof, the job shows it as approved the next time it is opened.
- **Proof Library job list**: each new job is also added to the Proof Library's job list, `Z:\Proofs\_Job_Links\Job_Links.csv`
  (`job_links` in `config.ini`; `off` turns it off), once under its job number and once under its ticket, with the
  proof it got (or its UPC, or for special jobs its customer and label size), so typing or scanning either number in
  the Proof Library finds it. Job Manager only adds rows; if `Z:\Proofs` can't be reached nothing is written, and the
  button adds the job when it is clicked. Jobs made before this work the same way the first time the button is used.
- **Job status follows the proof**: the New job form shows the proof for the UPC beside the matched template
  (approved, waiting for customer approval, or none) and the status the job will start in. A new UPC job whose proof
  is approved starts **Pending**; one whose proof is waiting for customer approval, or that has no approved proof,
  starts **On Hold** with an important System note saying why. Once the proof is approved in the Proofs tab the job
  moves to Pending by itself (checked every minute and whenever the job is opened) and gets a second System note.
  A hold set by a person is never lifted automatically. `hold_jobs = 0` under `[proofs]` turns this off.
- **Roll sheet and proof print silently on the host PC**: when a job with rolls is created, the host PC turns its roll
  tracking sheet into a PDF with Edge or Chrome running without a window (saved as `Print\Roll sheet.pdf` in the job
  folder) and prints it on its default printer, then prints the proof the same way. Nobody needs a shortcut or any setup
  on their own PC. Printing uses SumatraPDF if it is installed (no window at all), else Adobe Reader, else Windows' own
  Print. Sheets print one after another in the background, so creating a job never waits for the printer. A sheet that
  fails to print is recorded in the job's activity log; the job and its files are unaffected. `config.ini` `[printing]`
  `roll_sheet = browser` goes back to each PC's own browser printing (the old shortcut method). If the host PC has
  neither Edge nor Chrome, the browser method is used automatically.
- **Roll tracking**: pick any roll; Complete, Left in progress (with a note), Reopen.
  The app asks who did it at that moment. Nobody signs in.
- **Tools**: roll tracker sheet, checklist, encoding database, serial lookup.
- **BarTender**: the template is copied into `Print\`. Each job shows **Copy path** buttons
  for the template and the encoding database so they can be pasted into BarTender's file box.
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
