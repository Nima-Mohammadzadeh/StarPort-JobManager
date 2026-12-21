# How each part works

The detail behind the [README](../README.md): what the app does, where it puts things, and what happens when something
is missing.

- **Jobs**: open jobs, search, status, roll progress, a reorderable **Priority** card and a recent activity feed.
- **New job**: Standard (UPC + serials) or **Special** (no UPC; nothing outside the normal process gets serials).
  Folder: `Customer\Label size\MM.DD.YY - <ticket>`.
- **One job per ticket**: a ticket that already has a job can't be reused (cancel the old job to redo it). The form
  warns as soon as the ticket is typed, and the server refuses a simultaneous duplicate.
- **Data sheets** (Special jobs, own customer only): GO2 (random EPC), CDO, Venture Research and Excelta get a data
  sheet written as values, with one never-repeating serial series per customer. Typing the customer selects it;
  **None** skips it. Layouts, start numbers and limits: [data-sheets.md](data-sheets.md).
- **Other customers' data sheets**: Tools > Customer data sheets sets up a new customer's sheet without code, and
  a job's ⋯ menu > **Build roll tracker from data file** cuts a job's Data file into rolls. See
  [data-sheets.md](data-sheets.md).
- **Add data to a job**: **Add data** on a standard, CDO or GO2 job (not archived) adds labels after the fact. The preview
  shows the new serial range, rolls and files before anything is taken. New serials are never reused (they may not sit
  next to the original range), rolls continue the numbering and files are named `_ADD<n>`; existing files and rolls
  never change. A completed job reopens. Each addition is stored in `job_additions`, which the serial safety nets,
  backups and the restore tool all read.
- **Proofs**: a new job with a UPC looks it up in the proof registry (`Proof_Registry.xlsx`, sheet Proof Registry,
  columns UPC / Item Number; path in `config.ini` under `[proofs]`), copies the approved PDF to the job's `Proof` folder,
  checks it against the registry's SHA-256 and prints it on the host PC's default printer. With several proofs, this
  customer's newest is used and a warning shows. No match, an unreachable `Z:` or a missing PDF only adds a warning.
  Making a job never changes the registry. `auto_print = 0` copies without printing; `print_command` can name SumatraPDF.
- **Proof holds**: a new UPC job whose proof is approved starts Pending. With no approved proof it starts On Hold with a
  note, and is checked every minute: once the proof is approved it moves to Pending, or In Progress if a roll was already
  run. A status set by a person is never overridden. `hold_jobs = 0` turns this off.
- **Proofs tab**: the Proof Library runs inside Job Manager at `/proofs/`. Anyone can search and build proofs; held
  proofs, new PDFs and follow-ups need the Proofs admin sign-in.
- **Ribbon**: Paper takes AWXFH, BOPP and HDPE take AXR1, Clear Wet takes AWR1. Labels up to 2.56" wide take the 2.56"
  ribbon, wider ones 4.33". Each job estimates the rolls it needs; **Tools > Ribbon inventory** compares that with the
  rolls on hand and marks what to reorder. Roll length, gap and waste are in Shared settings.
- **Complete with open rolls**: the app asks first, then marks those rolls done with the job.
- **Silent printing on the host PC**: when a job with rolls is created, the host turns the roll sheet into a PDF with Edge
  or Chrome (no window), saves it as `Print\Roll sheet.pdf`, prints it, then prints the proof. Nobody needs setup on their
  own PC. Printing uses SumatraPDF if installed, else Adobe Reader, else Windows Print, one sheet at a time in the
  background. A failed print is logged in the job's activity and never affects the job. `config.ini` `[printing]`
  `roll_sheet = browser` returns to each PC's own browser printing; it is also used if the host has neither Edge nor Chrome.
- **Roll tracking**: pick a roll; Start, Complete, Left in progress (with a note), Reopen. The app asks who did it each time;
  nobody signs in. The Database card is explained in [database-guide.md](database-guide.md).
- **Backups** (Settings, first panel): shows where each kind of data lives (app database, serial registry,
  serial journal, job folders, Master Templates, `config.ini`), whether it is reachable and whether backups cover it,
  with plain warnings (no backup, overdue, only on this PC, registry offline). Every backup is verified by opening its
  copy of the database; **Check the latest backup** repeats that on demand. With no backup folder set, backups go to
  `backups` next to the app; set a folder on the share for real protection (it also turns on the serial journal).
  A header warning shows whenever backups need attention.
- **Rewind page (Android tablets)**: for rewind operators at `http://<host-ip>:5050/rewind`, not in the desktop menu.
  They scan the QR sign (Settings, Tablets and handhelds, Print QR sign), tap **Open Rewind** and add it to the home
  screen. They pick an open job (new jobs appear within seconds), see every roll as on the printed sheet, and **scan a tag with the fob** (Serial Magic
  types it): the page jumps to that roll and shows its label, calling out FIRST and LAST. The job list search takes a
  scan too, and a **ticket number plus Enter** opens that job; the scan box inside a job takes a ticket as well.
  Read-only.
- **Floor page (Zebra RFID handhelds)**: for encoders at `http://<host-ip>:5050/floor`, from the same QR sign
  (Settings, Tablets and handhelds, Print QR sign). Pull the trigger on a tag to open its roll with one big button
  for the next step; names come from the **Encoders** box in Settings. DataWedge setup and tuning:
  [floor-page.md](floor-page.md).
- **Tools**: for work that has no job, or fill the form from an existing one with **Fill from ticket #** (it never
  changes the job).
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

## Serial numbers, in short

Every range is kept in three places: the **registry** (`serial_registry\<UPC>.txt`),
a copy in the **app database**, and the **journal** in the backup folder. The next serial
is past the highest end in any of them, so one lost or rolled-back record can't cause
reuse. If the registry can't be reached, a job only gets serials after someone confirms
the start serial; the range is written to the registry when it is back, and any overlap
is flagged as a conflict.

## Updating the Help pages

The pages are `help/app/guide.md` (how each screen works) and `help/app/jm.md` (problems and fixes). Each `### `
heading is a page; end it with `{#short-id}` to give it a fixed address like `#help/jm/short-id`. The app picks up
changes without a restart.

What's new is read from `CHANGELOG.md` (the last 8 versions). Team tips, their photos and the "Did this page
help?" answers are kept in the app database, so they are in every backup.
