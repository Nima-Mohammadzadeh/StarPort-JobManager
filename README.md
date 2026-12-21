# Job Manager 3.9.0 — encoding team edition

Job Manager tracks RFID label jobs from ticket to finished rolls: the job and its folder, serial numbers, encoding
databases, templates, proofs, ribbon and roll progress.

One host PC runs the app. Everyone else opens it in a browser, with nothing to install and no sign-in.

| Who | Address |
|---|---|
| Office and encoding PCs | `http://<host-ip>:5050` |
| Encoders with a Zebra handheld | `http://<host-ip>:5050/floor` |
| Rewind tablets | `http://<host-ip>:5050/rewind` |

Handhelds and tablets share one QR sign: Settings > Tablets and handhelds > **Print QR sign**.

**Go to:** [What's in it](#whats-in-it) · [Install](#install-on-a-new-host-pc) · [Update](#update-to-a-new-version) ·
[Go back](#go-back-to-the-previous-version) · [Settings](#settings-worth-knowing) · [Data and backups](#data-and-backups) ·
[Something wrong?](#something-wrong) · [For developers](#for-developers)

## What's in it

| Screen | What it does |
|---|---|
| **Jobs** | Search and filter jobs, set priority, see recent activity. **New job** makes one job, **Batch add** makes many from Excel. |
| **Job details** | Everything about one job. The green button is always the next step: Start job, Roll tracking, Mark complete. |
| **Roll tracking** | Start, pause and complete rolls. The Database card says which file to print from and when to change it. |
| **Archive** | Finished and cancelled jobs, with search, Export CSV and Move back to jobs. |
| **Templates** | BarTender templates by customer, with label pictures and a flag on older versions. |
| **Proofs** | Find, build and approve customer proofs. |
| **Tools** | Roll sheets, encoding databases, roll tracker from a data file, serial numbers, ribbon inventory, customer data sheets, suggestions box. |
| **Settings** | Backups, printers, this PC, handhelds, stock list, shared settings. |
| **Help** | Short how-tos and fixes. The **?** at the top opens Help for the screen you're on. |

Two rules to know:

- **A new UPC job without an approved proof starts On Hold.** It moves on by itself once the proof is approved.
- **One job per ticket.** To redo a ticket, cancel its old job first.

How each part works in detail: [docs/features.md](docs/features.md).

## Install on a new host PC

You need Windows, [Python 3.10 or newer](https://www.python.org/downloads/) (tick **Add Python to PATH**), Edge or
Chrome, and internet the first time.

1. Copy this folder to the host PC, for example `C:\JobManager`.
2. Copy `config.ini.example` to `config.ini` and set `z_drive_base` to the shared customer folder:
   `\\10.44.4.15\Starport Tech Shared Drive\3 Encoding and Printing Files\Customers Encoding Files`.
   Leave `database` and `serial_registry` blank to keep them on the host.
3. Double-click `new_install.bat` **once**. It makes the empty database.
4. Double-click `run.bat`. Keep its window open; closing it stops the app.
5. In Settings > Backups, set the **Backup folder** to one on the share and press **Back up now**.

Coming from the old app? Stop Job Manager and drag the old app's folder onto `import_old.bat`. It shows a preview first.

## Update to a new version

1. In Settings > Backups, press **Back up now**, then **Check the latest backup**.
2. Close the Job Manager window on the host PC.
3. Copy the current app folder somewhere safe. You need it to go back.
4. Copy all the new files and folders over the app folder, including `services`, `routes`, `static`, `help` and
   `proof_library`. Your own `local.db`, `serial_registry`, `config.ini` and `backups` are not in the download, so they stay.
5. Start `run.bat`. If the database needs upgrading, the window says `safety copy before version N`, then
   `updated to version N`.
6. Refresh the browser on each PC. Check that Jobs, Templates and Proofs open and that Settings > Backups shows no warning.

Never run two copies of the app. Job Manager refuses to start from a folder that has no database, so a copy unzipped
in the wrong place can't quietly start a second one.

### First update from 3.9.0 or older

- **The database is upgraded.** 3.9.0 can't open it afterwards; see [Go back](#go-back-to-the-previous-version).
- **Set the Proofs admin password.** Add `admin_password` (12 or more characters) under `[proofs]` in `config.ini`. Until
  then, Proofs uses the temporary sign-in written in `config.ini.example`.
- **Decide on proof holds.** They are on. `hold_jobs = 0` under `[proofs]` makes every job start Pending, as before.
- **Retire the separate Proof Library**, once the Proofs tab shows your proofs:
  1. Close its window and remove its shortcut or startup entry.
  2. Change bookmarks from `http://<host-ip>:8765` to `http://<host-ip>:5050/proofs/`.
  3. Leave `library_url` blank in `config.ini`.
  4. Rename the old program folder (for example `C:\Proof_Library`) and delete it after a week of normal use.
     **Keep `Z:\Proofs`:** the registry, PDFs, held proofs and label specs live there.

## Go back to the previous version

1. Close the Job Manager window.
2. Put the previous version's files back over the app folder.
3. If the update upgraded the database, move `local.db` (and `local.db-wal` and `local.db-shm` if they are there) to
   another folder. Then rename the safety copy beside it, `local.db.before-vN-<date>`, to `local.db`.
4. Start `run.bat`.

Jobs and roll changes made since the update are not in the safety copy, so note them down first. Leave `serial_registry`
alone: serials used since the update stay used.

## Settings worth knowing

In the app, under **Settings**:

| Setting | Where |
|---|---|
| Backup folder, how often (6 hours), how many to keep (60) | Backups |
| Printer names | Printers |
| Names encoders pick from | Tablets and handhelds |
| Item codes with their label size and inlay | Stock list |
| Template folders, default overage, auto-archive (32 hours), ribbon roll length | Shared settings |
| Your name, silent printing and Open folder on this PC | This PC |

In `config.ini` on the host PC (restart the app after a change; every line is explained in `config.ini.example`):

| Section | What it sets |
|---|---|
| `[paths]` | Database, serial registry and customer job folders. The app won't start if the database or registry path can't be reached. |
| `[server]` | Address and port (5050) |
| `[proofs]` | Proof registry, proof printing, Proofs tab, admin password, holds |
| `[printing]` | Whether the host PC or each browser prints roll sheets |

## Data and backups

| Data | Where it lives | In the backups? |
|---|---|---|
| Jobs, rolls, notes, settings, team tips | `local.db` on the host | Yes |
| Serial numbers | `serial_registry\` on the host, plus a copy in the database and a journal in the backup folder | Yes |
| `config.ini` and template pictures added in the app | App folder | Yes |
| Job folders, Master Templates, `Z:\Proofs` | The share | No, IT backs up the share |

Settings > Backups > **Where your data lives** shows the real paths and whether each can be reached. With no backup folder set,
backups stay on the host PC only, and the app warns about it.

**Serial numbers are never reused.** The next serial is always past the highest one in the registry, the database and the
journal. If the registry can't be reached, a job gets serials only after someone confirms the start number. Never edit or
delete files in `serial_registry`.

## Something wrong?

| Problem | What to do |
|---|---|
| The page won't open | Check that the Job Manager window is open on the host PC. If not, start `run.bat`. |
| "Python is not installed" | Install Python and tick **Add Python to PATH**. |
| It stops with "not reachable" | A path in `config.ini` can't be reached. Reconnect the share or fix the path. |
| It says there is no database | You started a copy in the wrong folder. Start the real one. |
| It says the database is a newer version | Old app files were started. Start the newer version, or [go back](#go-back-to-the-previous-version). |
| A job is On Hold and shouldn't be | Look at its Proof section. Approve or build the proof, or press **Resume job**. |
| Backup or serial warning at the top | Click it. It opens the page that says what to do. |
| Database damaged or host PC replaced | Follow [RESTORE.md](RESTORE.md). |

More fixes are in the app under **Help**. Error details appear in the Job Manager window on the host PC.

## For developers

Python and Flask, with SQLite and plain HTML, CSS and JavaScript (no build step).

```bash
pip install -r requirements.txt pytest
python mock_demo/run_mock.py            # demo copy with made-up jobs, http://127.0.0.1:5051
python -m pytest -q -o tmp_path_retention_policy=none --basetemp=<scratch folder>
```

Use the demo for trying things out. Never start the real app, or its import, seed or restore scripts, against live data
to test.

| Where | What |
|---|---|
| `app.py` | Start-up only |
| `services/` | What the app does |
| `routes/` | Pages and web calls, one file per area |
| `templates/`, `static/` | The desktop, floor and rewind screens |
| `proof_library/` | The Proofs tab ([its README](proof_library/README.md)) |
| `migrations.py` | Numbered database upgrades |
| `help/app/` | The Help pages. Edit the text and it shows without a restart |
| `tests/` | Automated tests; each runs on a throwaway copy |

- [docs/architecture.md](docs/architecture.md): layout, rules and every file
- [docs/features.md](docs/features.md): how each part behaves
- [docs/data-sheets.md](docs/data-sheets.md): customer data sheets (GO2, CDO, Venture Research, Excelta and your own)
- [docs/database-guide.md](docs/database-guide.md): the Database card in Roll tracking
- [docs/floor-page.md](docs/floor-page.md): Zebra handheld and DataWedge setup
- [CHANGELOG.md](CHANGELOG.md): what changed in each version
- [CLAUDE.md](CLAUDE.md): safety, testing, pull request and release rules
