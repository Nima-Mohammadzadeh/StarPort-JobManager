# Job Manager architecture

How the Python side is laid out since app.py was split (it was one file of about 4,900 lines once PRs 22, 35, 48, 67, 68, 69 and 71 were in). The pages
(`templates/`) are not covered here.

## Layers

```
app.py          start-up only: makes the Flask app, registers routes/, brings the database up to
                date (init_db), starts the background work, serves with waitress
routes/         HTTP: one Flask blueprint per area. Reads the request, calls services/, answers JSON
services/       what the app does. No routes, no request parsing
<top level>     the engines the services use, unchanged by the split: db.py, config.py,
                migrations.py, serial_store.py, serial_registry.py, sheet_serials.py, generators.py,
                checklist_generator.py, backup.py, proofs.py, rollprint.py, ribbon.py, stock_parts.py,
                custom_sheets.py, data_rolls.py, db_guide.py, help_pages.py, help_store.py,
                proof_engine.py, template_preview.py,
                safe.py (file names stay in their folder, errors in plain words)
```

Rules (tests/test_architecture.py checks them):

- `services/` never imports `routes/` or `app.py`.
- A `routes/` module never imports another route module. Shared code goes in `services/`, or in
  `routes/common.py` for response helpers.
- `app.py` has no routes. Add a route to the blueprint for its area, or add a new blueprint to
  `routes/__init__.py`.
- A service that can refuse returns `(body, http_status)`. A refusal is `fail(message, code)` from
  `services/common.py`. The route answers with `reply(result)` from `routes/common.py`.
- `APP_VERSION` stays in `app.py` (the release rules set it there). Code reads it with
  `services.common.app_version()`.

## Modules

| Module | What it holds |
| --- | --- |
| `services/common.py` | `now_str`, `requested_by` (who made the request), `log_activity`, `job_label`, `parse_int`, `fail`, statuses |
| `services/settings.py` | `get_settings` (never fails on a bad stored number), `save_settings`, printer and operator lists |
| `services/jobs.py` | job records: job numbers, duplicate tickets, the Jobs/Archive search, rolls, additions, notes, files, priority numbering, the database guide for a job |
| `services/encoding.py` | taking serial or sheet numbers and writing data files. Shared by new jobs and added data |
| `services/job_create.py` | `create_job`: a list of steps, undone in one place if a later step fails (job_build.py) |
| `services/job_add.py` | `add_data`: more labels for an existing job |
| `services/rolls.py` | every roll change: `open_for_roll_change` (job open, rolls exist, write lock held), `set_rolls`, `assign_printer` (asks the encoder to confirm a database change), `done_through`, finishing open rolls on Complete |
| `services/batch.py` | batch add: checking and filling each row (`prepare_batch`), shared by Check and Create |
| `services/suggestions.py` | the suggestions box table and list |
| `services/tag_lookup.py` | what a scanned tag or ticket belongs to (read only) |
| `services/template_match.py` | picking the template for a new job |
| `services/template_library.py` | the Master Templates index, copying a template into a job, rename/move/replace/remove, the sync (one at a time) |
| `services/template_pictures.py` | label pictures: added on the page, the Template Pictures folder, or found inside the .btw |
| `services/job_proof.py` | a job's status follows its proof: On Hold until approved, then Pending (checked once a minute) |
| `services/ribbon_stock.py` | ribbon estimate per job, what open jobs need, rolls on hand |
| `services/backups.py` | backup zips, their check, the timer and the health light |
| `services/serial_upkeep.py` | serial checks at start-up, the background sync, conflict logging, `serial_health` |
| `services/archive.py` | auto-archive of completed (and cancelled) jobs |
| `routes/pages.py` | the main page, the rewind and floor pages with their links and QR signs, per-PC helper downloads |
| `routes/lookups.py` | `/api/meta`, `/api/stamp`, `/api/upc`, ticket check, activity |
| `routes/jobs.py` | `/api/jobs/...`: list, create, detail, edit (Complete asks about open rolls), archive, delete, notes, files, folder |
| `routes/archive.py` | the Archive page's list, CSV export and bulk move back |
| `routes/batch.py` | batch add check and create |
| `routes/rolls.py` | roll changes, printer board, floor job list |
| `routes/db_changes.py` | the database guide for a job: load, confirm switch, report a problem |
| `routes/data_files.py` | a job's data files, building the roll tracker from a data file |
| `routes/rewind.py` | rewind job list, one job, tag lookup |
| `routes/proof_library.py` | the Proofs tab (`/proofs/` is passed to the Proof Library, `proof_library/`, by proof_engine.py) and a job's proof status |
| `routes/ribbon.py` | ribbon inventory |
| `routes/sheets.py` | customer data sheets set up in Tools |
| `routes/suggestions.py` | the suggestions box |
| `routes/help.py` | Help pages, phone help, page feedback, team tips and their pictures |
| `routes/stock.py`, `priority.py`, `templates.py`, `settings.py`, `serials.py`, `tools.py` | the API of that area |
| `routes/common.py` | `err`, `reply`, and the gzip hook (pages, JSON and `/static` files) |

## Main files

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

## Adding something

- A new API call: add it to the blueprint for its area in `routes/`, with the work in a service.
- New business logic: a function in the service for its area. If no service fits, add a module to
  `services/` and keep it free of Flask request handling.
- A test that needs to replace a function (monkeypatch) patches the module that calls it, for
  example `jm.encoding.generate_db_files` or `jm.job_create.PROOF_AUTO_PRINT`. The `jm` fixture
  has `encoding`, `job_create`, `job_add`, `generators`, `proofs` and `backup` for this.
- Older callers can still use `app.create_job`, `app.add_data`, `app.get_db`, `app.init_db`,
  `app.make_backup` and the other names listed in app.py.

## Measured before and after the split

Measured before PR 57 went in. Same machine, 400 jobs (half archived), median of 15 requests, in milliseconds, two runs each,
PR 70 before the split (7793f2c) against after. Differences are within noise: the split is for
maintenance, not speed.

| | Before | After |
| --- | --- | --- |
| import app (s) | 0.36-0.38 | 0.36-0.38 |
| create a job | 74 | 75 |
| /api/stamp | 1.4 | 1.6 |
| /api/meta | 3.9-4.1 | 3.5-3.6 |
| /api/floor | 4.6-5.0 | 4.7-4.8 |
| /api/rewind/jobs | 4.0 | 4.0 |
| /api/jobs/<id> | 1.2 | 1.1-1.2 |

What did get faster: `static/js/app.js` (275 KB) and `static/css/app.css` (121 KB) now go out
gzip-compressed, about 82 KB for the script, compressed once per file and then served from memory.
A browser that has them still gets a 304.

## Still open

- An index on `jobs(upc)` would speed tag lookups and the UPC form on a large database. It needs a
  new migration; take the next free number (6).
- `get_settings()` opens a database connection each time. Cheap today (about 0.1 ms); pass the
  settings along where one request reads them more than once.
- There is no sign-in. Anyone on the network can change jobs, settings and templates.
- Background threads report with `print`. Moving them to `logging` with a file would keep a record
  after the console window is closed.
- `activity` and `job_rolls` grow without limit. At current volume that is years away from
  mattering; an archive table or a yearly export would be the fix.
