# Reorg plan: dead code and root layout

Status: **waiting for approval. Nothing in the repo has been changed.** This file is untracked on purpose
(a committed `.md` in the top folder would ship to host PCs).

Base: `main` at `3c4b317` (4.0.0). Line numbers below are from that commit.

## Short version

- **The repo is already lean.** No file or folder is provably dead. The delete list is five small code edits.
- **The reorg is ten Python modules** moving from the top folder into `jobmanager/`. Top-folder `.py` files go
  13 → 3 (`app.py`, `config.py`, `update.py`). Tracked root entries go 40 → 30. The app folder on a host PC goes
  from 25 root files to 15.
- **The other root files stay.** Twelve are pinned by the updater already installed on host PCs or by git itself.
  The rest are cheaper and safer to leave (reasons in section 5).
- **The whole plan was rehearsed** in a throwaway clone: 1678 tests passed after every commit, same as today.
  A simulated update from 4.0.0 (and from 3.12.0, 3.15.2, 3.19.0, 3.21.0) onto the new layout passed 660 checks,
  including that serial numbers continue with no reuse across update, revert and update again.
- **One real hazard was found and designed out:** on a host PC that has never used `update.bat`, the ten old files
  stay in the app folder. The app never reads them, but deleting them by hand breaks `revert.bat`. See decision 3.

## Decisions I need from you

1. **Layout.** Approve the layout in section 1 (`core/`, `serials/`, `updates/`, `backup.py`)?
   The layout critic objected to `core/`: it is a layer name where the other folders are product areas, and
   `migrations.py` imports the serial modules, so `core` and `serials` depend on each other (no import cycle, checked).
   Alternative: no `core/` folder; `safe.py`, `db.py`, `migrations.py` go flat in `jobmanager/` beside `backup.py`.
   My recommendation: keep `core/`. Either way I re-run every check in Phase 4.
2. **Scope.** Move all ten, or hold back `db.py` (commit 6) and/or the four serial modules (commit 7)?
   Both were rehearsed, and so was "serials moved, `db.py` left in the root" (1678 passed).
   Note: `jobmanager/__init__.py` says `db.py` stays in the top folder because "the updater and the launchers look for
   it there". That is not so: no released updater or `.bat` file touches `db.py`. My recommendation: move all ten.
3. **Old copies on the host PC.** Please look in the host's app folder before this is released:
   - Is there a file called `.update.json`? (It exists if `update.bat` has ever been used there.)
   - Are there old scripts in the top folder: `restore_backup.py`, `seed_serials.py`, `seed_serials.bat`,
     `import_old.py`, `import_old.bat`?

   If `.update.json` is there, the update removes the ten old files by itself and nothing more is needed.
   If it is not there (or you can't check), I recommend shipping ten one-line files under the old names for one
   release. Each only raises "this moved to jobmanager/…". The old updater then replaces the stale copies, old
   scripts stop with a clear message, revert still works, and the release after removes them everywhere.
   This was tested in the simulation. Cost: the top folder still has 13 `.py` files for one release.
4. **Two instruction files.** I will not edit these without your yes on the exact text:
   - `CLAUDE.md:51`: `(proofs, help and output have their own folders there)` →
     `(proofs, help, output, core, serials and updates have their own folders there)`
   - `.claude/skills/add-customer-data-sheet/SKILL.md:88`: `sheet_serials.py` → `jobmanager/serials/sheet_serials.py`
5. **Update test from 4.0.0.** The Windows job that runs the real `update.bat` and `revert.bat` starts from 3.15.2,
   3.15.1 and 3.13.0 only (`.github/workflows/tests.yml:49`). Add `4.0.0` and `3.21.0 4.0.0`? Recommended: yes.
   It is the only real `.bat` run from the version the host is on.
6. **Timing against open pull requests.** 12 are open; 10 touch `app.py`, and four touch a module that moves
   (#151 `serial_registry.py` and `migrations.py`, #153 and #146 `migrations.py`, #159 `serial_store.py`).
   Git follows the renames, so their edits carry over; expect small conflicts in the import block at the top of
   `app.py` and in the README files table. Details in section 9. Merge the reorg before or after them, your call.
   I can rebase the reorg quickly because every edit is listed here.

## 1. Current and proposed tree

Current (40 tracked root entries: 30 files, 10 folders):

```
StarPort-JobManager/
├── .claude/      hooks/guard_live_data.py, skills/ (5), launch.json, settings.json
├── .github/      workflows/ (tests.yml, release.yml), scripts/release_plan.py, CODEOWNERS, pull_request_template.md
├── docs/         data-sheets.md, ideas-later.md, encoding-schemes/, proofs/, superpowers/   (44 files)
├── help/         app/guide.md, app/jm.md
├── jobmanager/   __init__.py + 13 flat modules, help/ (3), output/ (4), proofs/ (8)
├── mock_demo/    run_mock.py, seed_demo.py, seed_templates.py
├── static/       fonts/, proofs/   (18 files)
├── templates/    index.html + 5 partials
├── tests/        123 files
├── tools/        __init__.py, restore_backup.py, import_old.py/.bat, seed_serials.py/.bat
├── .gitattributes  .gitignore
├── CHANGELOG.md  CLAUDE.md  README.md  RESTORE.md
├── VERSION  config.ini.example  pytest.ini  requirements.txt  requirements-dev.txt
├── app.py  config.py  update.py
├── backup.py  custom_sheets.py  db.py  host_stop.py  migrations.py  safe.py
│   serial_registry.py  serial_store.py  sheet_serials.py  update_check.py      ← the 10 loose modules
└── run.bat  run.sh  update.bat  revert.bat  new_install.bat  restore_backup.bat
```

Proposed (30 tracked root entries: 20 files, 10 folders; no new top-level name):

```
StarPort-JobManager/
├── .claude/  .github/  docs/  help/  mock_demo/  static/  templates/  tests/  tools/     unchanged
├── jobmanager/
│   ├── __init__.py            docstring rewritten
│   ├── core/                  NEW: the database and the guards the rest of the app shares
│   │   ├── __init__.py        docstring only
│   │   ├── safe.py            ← safe.py
│   │   ├── migrations.py      ← migrations.py
│   │   └── db.py              ← db.py
│   ├── serials/               NEW: everything that hands out numbers
│   │   ├── __init__.py        docstring only
│   │   ├── serial_registry.py ← serial_registry.py
│   │   ├── serial_store.py    ← serial_store.py
│   │   ├── sheet_serials.py   ← sheet_serials.py
│   │   └── custom_sheets.py   ← custom_sheets.py
│   ├── updates/               NEW: the app's side of updating (update.py itself stays in the top folder)
│   │   ├── __init__.py        docstring only
│   │   ├── update_check.py    ← update_check.py
│   │   └── host_stop.py       ← host_stop.py
│   ├── backup.py              ← backup.py  (flat: a folder named backups is blocked by the guard, .gitignore and the test copy)
│   ├── attention.py … template_zip.py   13 flat modules, unchanged
│   └── help/  output/  proofs/           unchanged
├── .gitattributes  .gitignore
├── CHANGELOG.md  CLAUDE.md  README.md  RESTORE.md
├── VERSION  config.ini.example  pytest.ini  requirements.txt  requirements-dev.txt
├── app.py  config.py  update.py
└── run.bat  run.sh  update.bat  revert.bat  new_install.bat  restore_backup.bat
```

File names do not change, only folders. That is deliberate: a renamed module would lose the automatic
"old name still imported" test.

## 2. Delete list

Five edits. Each was checked by three independent critics (dynamic use, CLI/build/CI, test runners). All three
confirmed all five. Nothing was downgraded. All five together: 1678 passed.

No whole file or folder is on this list. Everything uncertain is in section 7.

| # | Where | Edit | Proof nothing uses it |
|---|-------|------|-----------------------|
| 1 | `app.py:2926` (`api_regenerate`) | `rolls = ensure_rolls(conn, job)` → `ensure_rolls(conn, job)`. **Keep the call**, drop only the name. | `rolls` is never read after that line (function read in full; bytecode differs by one instruction, `STORE_FAST rolls` → `POP_TOP`). No `locals()`, `eval` or `exec` in `app.py`. ruff F841, the only one in app code. |
| 2 | `templates/index.html:1186, 1333, 1425` | Delete the three `.rt-alert` CSS rules (one whole line each). | `git grep rt-alert` = 3 hits, the rules themselves. No JS builds the name (`rt-` + variable: 0 hits). The last code that produced the class (`rtAlertHtml`) was removed in commit `ef2e7ce`; the live one is `.rp-alert`. No CSS attribute selector on class. Help text is escaped, so a help page cannot add it. |
| 3 | `jobmanager/proofs/proof_renewals.py:7` | `from datetime import date, datetime` → `from datetime import datetime` | The bare name `date` is never read: the other 8 hits for the word are prose and `.date()` method calls. Other modules use only `assess`, `by_proof`, `parse` from this module. ruff F401. |
| 4 | `mock_demo/seed_demo.py:252` | Remove `up2 = `. **Keep the `upload(...)` call** (it seeds the Fabrikam demo proof). | `git grep -w up2` = 1 hit. The file runs as a script; nothing imports it. |
| 5 | `mock_demo/seed_templates.py:81` | `for ci, cust in enumerate(CUSTOMERS):` → `for cust in CUSTOMERS:` | `ci` has 1 hit. The seeded templates are identical before and after (36 `put()` calls in the loop, same order, same seeds). |

Care needed:

- Item 1: the same line occurs four times in `app.py` (2122, 2898, 2908, 2926) and the other three are used.
  Edit by the three-line block ending in `folder = job["folder_path"]`, which occurs once. Never replace-all.
- Items 1 and 4: no existing test notices if the *call* is removed too. For item 1 that would change behaviour
  (a job with no roll plan and an unreachable folder would end with 0 rolls instead of its plan). Rolls carry
  serial ranges, so commit 1 adds one test for it. It is written and passes before and after the edit.
- Item 2: no browser look was done, only text search and tests.
- Items 1 and 3 are also in open pull request #149 with identical edits, so they will not conflict.
- Do not use `ruff --fix`: it would also remove `PROOF_REGISTRY` from `jobmanager/proofs/proof_library.py:17`,
  which is used (`PLIB.PROOF_REGISTRY` in `app.py` and in tests).

## 3. Move map

All moves use `git mv`. In the rehearsal git detected every one as a rename (98–100% similar), and
`git log --follow` shows full history for each file.

| # | Old path | New path | Commit |
|---|----------|----------|--------|
| 1 | `safe.py` | `jobmanager/core/safe.py` | 2 |
| 2 | `update_check.py` | `jobmanager/updates/update_check.py` | 3 |
| 3 | `host_stop.py` | `jobmanager/updates/host_stop.py` | 3 |
| 4 | `backup.py` | `jobmanager/backup.py` | 4 |
| 5 | `migrations.py` | `jobmanager/core/migrations.py` | 5 |
| 6 | `db.py` | `jobmanager/core/db.py` | 6 |
| 7 | `custom_sheets.py` | `jobmanager/serials/custom_sheets.py` | 7 |
| 8 | `sheet_serials.py` | `jobmanager/serials/sheet_serials.py` | 7 |
| 9 | `serial_store.py` | `jobmanager/serials/serial_store.py` | 7 |
| 10 | `serial_registry.py` | `jobmanager/serials/serial_registry.py` | 7 |

New files: `jobmanager/core/__init__.py`, `jobmanager/serials/__init__.py`, `jobmanager/updates/__init__.py`.
Each holds one docstring line and **no imports** (a test will pin that; an import there would create a real cycle).

### Every line that must change

40 import statements and 12 module-name strings, all found by an AST scan of every `.py` file and confirmed by
the rehearsal (each old line checked by text and number; none missing, none extra). Aliases (`DB`, `MIG`, `R`, `SS`,
`SHEETS_SEQ`, `CUSTOM`, `UPDATES`) keep their names, so `app.SS` and the rest of the updater contract are unchanged.

**1. `safe.py`**
- `app.py:56`, `serial_registry.py:39`, `jobmanager/output/generators.py:10`:
  `from safe import inside` → `from jobmanager.core.safe import inside`
- `jobmanager/output/checklist_generator.py:10`: `from safe import explain, inside` → `from jobmanager.core.safe import explain, inside`
- `tests/test_own_copy.py:27-30`: load `jobmanager.core.safe` instead of `safe`; expect
  `FROM_THE_REPO == ["jobmanager", "jobmanager.core", "jobmanager.core.safe"]`

**2. `update_check.py`**
- `app.py:74`: `import update_check as UPDATES` → `from jobmanager.updates import update_check as UPDATES`
- `tests/test_update_check.py:12`: `import_module("update_check")` → `import_module("jobmanager.updates.update_check")`
- Unchanged: its own `import update as UPDATER` (line 11). `update.py` stays in the top folder.

**3. `host_stop.py`**
- `app.py:60`, `tests/test_host_stop.py:14, 142`: `import host_stop` → `from jobmanager.updates import host_stop`
- `tests/test_host_stop.py:103, 114`: `source.load("host_stop")` → `source.load("jobmanager.updates.host_stop")`
- Unchanged: the `.stop-token` file name and exit code 42 (shared with installed updaters by value).

**4. `backup.py`**
- `app.py:48`, `tools/restore_backup.py:65`: `import backup` → `from jobmanager import backup`
- `tests/source.py:11`: `NEVER` entry `"backup"` → `"jobmanager.backup"`

**5. `migrations.py`**
- Inside the file, line 154 (`INLAY_ART`): one `os.path.dirname(...)` → three, because the file is two folders
  deeper and the art is in `static/proofs/inlays`. The only code change in any moved file. One test guards it
  (`tests/test_proof_builder.py::test_six_inlays_to_start_with`, confirmed by mutation).
- `app.py:44`, `tools/restore_backup.py:63`: `import migrations as MIG` → `from jobmanager.core import migrations as MIG`
- `tests/conftest.py:159`: `import_module("migrations")` → `import_module("jobmanager.core.migrations")`
- `tests/conftest.py:167`: the "is this install's own file" check compares the exact path instead of the folder:
  `assert os.path.samefile(m.__file__, os.path.join(self.root, *m.__name__.split(".")) + ".py"), …`
  This line must be in whichever of commits 5, 6, 7 lands first; without it every test using `jm` errors.

**6. `db.py`**
- `import db as DB` → `from jobmanager.core import db as DB` at: `app.py:42`, `custom_sheets.py:33`,
  `serial_store.py:25`, `sheet_serials.py:25`, `jobmanager/help/help_store.py:15`,
  `jobmanager/proofs/proof_files.py:16`, `jobmanager/proofs/proofs.py:24`, `tools/restore_backup.py:56`
- `tests/conftest.py:158`: `import_module("db")` → `import_module("jobmanager.core.db")`
- `tests/source.py:11`: `"db"` → `"jobmanager.core.db"`
- `tests/test_own_copy.py:16`: `"db.py"` → `"jobmanager/core/db.py"`

**7. `custom_sheets.py`**
- `app.py:68`, `tools/restore_backup.py:60`: `import custom_sheets as CUSTOM` → `from jobmanager.serials import custom_sheets as CUSTOM`
- `tests/test_custom_sheets.py:242`, `tests/test_seq_sheet_contract.py:40`: `sys.modules["custom_sheets"]` → `sys.modules["jobmanager.serials.custom_sheets"]`

**8. `sheet_serials.py`**
- `import sheet_serials as …` → `from jobmanager.serials import sheet_serials as …` at: `app.py:47`,
  `custom_sheets.py:35`, `migrations.py:31`, `tools/restore_backup.py:59`,
  `tests/test_cdo.py:82, 122`, `tests/test_excelta.py:61`, `tests/test_venture.py:66`
- `tests/conftest.py:163`, `tests/source.py:11`: the dotted name

**9. `serial_store.py`**
- `import serial_store as SS` → `from jobmanager.serials import serial_store as SS` at: `app.py:46`,
  `migrations.py:30`, `sheet_serials.py:27`, `tools/restore_backup.py:58`
- `tests/conftest.py:161`, `tests/source.py:11`: the dotted name

**10. `serial_registry.py`**
- `import serial_registry as R` → `from jobmanager.serials import serial_registry as R` at: `app.py:45`,
  `backup.py:37`, `serial_store.py:26`, `sheet_serials.py:26`, `tools/restore_backup.py:57`
- `tools/seed_serials.py:120`: `from serial_registry import …` → `from jobmanager.serials.serial_registry import …`
  (drop this edit if #159 merges first; it removes that file)
- `tests/conftest.py:162`, `tests/source.py:11`: the dotted name
- `tests/test_own_copy.py:16`: `"serial_registry.py"` → `"jobmanager/serials/serial_registry.py"`

**Docs**
- `README.md` files table: rows 120–123, 125, 133, 135 get the new paths
- `jobmanager/__init__.py:1-5`: docstring rewritten (it says `db.py` stays in the top folder)
- `CLAUDE.md:51` and `.claude/skills/add-customer-data-sheet/SKILL.md:88`: only with your yes (decision 4)
- `tests/source.py:10` and `tests/test_own_copy.py:20`: two comments that would go stale
- `CHANGELOG.md`, Unreleased > Changed, one line:
  "More of the app's code moved into the `jobmanager` folder. Nothing changes on screen. On a PC that has used
  `update.bat` before, the update removes the old copies. On a PC that was set up or updated by copying files, the
  old `.py` files stay in the app folder: Job Manager no longer reads them, and `revert.bat` needs them to go back
  to the version before this one, so leave them where they are."

### What does not change

- **No config, script or build file names any of the ten modules.** Zero hits in every `.bat`, `run.sh`, both
  workflows, `release_plan.py`, `.gitattributes`, `.gitignore`, `pytest.ini`, `.claude/launch.json`,
  `.claude/settings.json`, the guard hook, templates, static JS, help pages and `RESTORE.md`.
- **`update.py`, `update.bat`, `revert.bat`, `run.bat`, `requirements.txt`, `VERSION`:** untouched.
- **`mock_demo/run_mock.py`:** already copies the top-level `.py` files plus packages, so the sandbox works as is.
- **Table names and data names that look like module names:** `sheet_serials` and `custom_sheets` are also database
  tables; `serial_registry` and `backups` are also data folders and config keys; `db` and `backup` are also keys in
  the updater contract. Only the import lines and the strings listed above change. No search-and-replace.
- **Comments that name a module by base name** (22 places, e.g. `(see migrations.py)`): left as they are. That is
  the house style for modules already in `jobmanager/`.

### Tests added with the moves

The suite stays green without these, but each closes a hole the move would open or that the critics found:

1. `tests/test_no_share.py:18-20` and `tests/test_mock_demo.py:42-44` scan only top-folder `.py` files for a
   built-in `Z:` path. After the move that is 3 files instead of 13. Make both walk the whole install.
2. `tests/test_own_copy.py`: add a test for the half of the harness that notices `config.py` loaded from the repo
   (the rewritten `safe` test no longer reaches it).
3. Every name in `tests/source.py` `NEVER` must be a real file (a stale entry is silent today).
4. No `jobmanager/**/__init__.py` contains an import.
5. `tests/test_update_contract.py:218-219` runs the tools with `--help` only, which exits before their imports.
   Add a preview run of each tool so a wrong import in a tool fails a test.
6. The `regenerate` test from section 2.

Items 1–4, 6 and half of 5 were written and run on the rehearsed tree: 1688 passed (1678 + 10 new).

## 4. Worth splitting later

Not part of this change. Splits come after the moves, each as its own pull request, so the move diffs stay pure
renames. With 10 open pull requests touching `app.py`, splitting it now would conflict with all of them.

| File | Size | Why | First cuts |
|------|------|-----|-----------|
| `app.py` | 5,537 lines, 148 routes | Start-up, settings, jobs, rolls, handheld, templates, proofs, backups and tools in one file | Self-contained route groups first (help, stock, custom sheets, helper installers, handheld `/api/rewind/*` at 2681–2887), then BarTender templates (3579–4569), then proofs routes. Risks: it runs as `__main__`, tests patch it in 64 places and read 406 `jm.app.<name>` attributes. |
| `templates/index.html` | 7,537 lines | CSS (9–1540), markup (1545–2509) and JS (2510–7533) in one page | Per-screen Jinja partials. 15 node tests cut code out by marker comments, and `tests/test_page_scripts.py:276` expects the inline script to be over 4,000 lines. |
| `jobmanager/proofs/proof_library.py` | 1,033 lines | Registry spreadsheet (815–1033), drafts (372–622) and search (655–812) | One module each |
| `jobmanager/output/generators.py` | 677 lines | QC sheet (475–677), EPC (24–112), data sheets (162–472) | Split behind the same import names |
| `tools/import_old.py` | 227 lines | `restore_backup.py` imports `merge_registry` from this run-once tool | Move `merge_registry` / `read_registry` next to the registry code (serial code: needs tests) |
| `jobmanager/output/checklist_generator.py` | 416 lines | One 404-line function | Break into sections |
| `tests/conftest.py` and test helpers | 228 lines + helpers | 12 helper functions copy-pasted across test files | Collect in one helper module |

The split list was produced by the audit and not re-checked by the critics.

## 5. What stays in the top folder, and why

| File | Why it stays |
|------|--------------|
| `app.py`, `config.py`, `VERSION`, `requirements.txt`, `run.bat` | The installed updater refuses a release without them (`MUST_HAVE`, `update.py:38`) and calls into them from the top folder. Same in every released updater, v3.12.0 to v4.0.0. |
| `update.py`, `update.bat`, `revert.bat` | The updater never removes its own files (`OWN_FILES`), so a moved copy would leave every host on the old updater for good. |
| `CHANGELOG.md` | Installed apps fetch it from the repo root to show release notes; the installed updater prints it. |
| `.gitattributes`, `.gitignore` | Git reads them at the root. They decide what ships to hosts and keep live data out of git. |
| `README.md` | Version title is read by a test and the release tooling; ships as the install guide. |
| `RESTORE.md`, `restore_backup.bat` | The emergency restore. The app, the page and older docs all say "in the app folder". A host with no `.update.json` would keep a stale copy in the first place a person looks. |
| `config.ini.example` | `config.py` copies it from its own folder on first start. Reads best beside `config.py`; no test covers that copy. |
| `pytest.ini` | Moving it means adding a path to every test command. If someone forgets, the suite still passes but keeps every temp copy and fills the disk. |
| `CLAUDE.md` | Holds the never-touch-live-data rules. Could live in `.claude/`; your call, not proposed here. |
| `run.sh` | Not pinned by anything. Kept beside `run.bat`. Question for you: does anyone use it? (The host is Windows.) |
| `requirements-dev.txt` | Could move to `tests/` (6 files, 7 lines; never ships). Not rehearsed, so not in this plan. Say so if you want it. |
| `new_install.bat` | Could move to `tools/` (3 files; ships to hosts). Not rehearsed, so not in this plan. Say so if you want it. |

Folders: `templates/` and `static/` are where Flask looks beside `app.py`. `help/` holds content a host may have
added to. `tools/` is run by path from `restore_backup.bat`. `mock_demo/site` is the one place the guard hook treats
as safe. `.claude/` and `.github/` are fixed by their tools. `docs/` and `tests/` are already folders.

## 6. Phase 4, after approval

Work on a branch from current `main`. No version bump. `update.py` untouched. Stage files by path, never `git add -A`.

| Commit | Contents |
|--------|----------|
| 1 | Dead code: the five edits, plus the `regenerate` test |
| 2 | `safe.py` → `jobmanager/core/` |
| 3 | `update_check.py`, `host_stop.py` → `jobmanager/updates/` |
| 4 | `backup.py` → `jobmanager/` |
| 5 | `migrations.py` → `jobmanager/core/` |
| 6 | `db.py` → `jobmanager/core/` (decision 2) |
| 7 | The four serial modules → `jobmanager/serials/` (decision 2) |
| 8 | Harness tests (section 3) |
| 9 | Docs and CHANGELOG; the stub files if you choose them (decision 3); the workflow matrix (decision 5) |

After every commit: the full suite and a search for leftover old-name imports. At the end I report exact results for:

- **Tests:** `python -m pytest -q -n auto --basetemp=<scratch>` (also runs the 18 node test files).
- **Linter:** the repo has no linter config. I will run `ruff check --no-cache --select F,E9 --exclude tests .`
  Today: 4 findings. Expected after: 2 (`proof_library.py:17`, a false positive, and an f-string with no
  placeholders in `serial_registry.py:188`; serial code, left alone).
- **Build:** there is no build step. I will run `python -m compileall` as the nearest thing.
- **Type check:** there is none in the repo. I will report it as not present, not as passed.
- **Host update simulation** on the final tree (the 26 tests from the rehearsal).
- **Sandbox:** restart `mock_demo` on port 5051 and compare the 42 GET routes with today's answers.
- **Windows update job** on the pull request: the only run of the real `update.bat` / `revert.bat`. Do not merge
  before it passes.

## 7. Needs a human check (not touched by this plan)

Nothing here is deleted or changed. Each is a question, not a finding of dead code.

Host PC
- Does the app folder have `.update.json`? Was the host ever updated by copying files over? Which version is it on?
- Are pre-3.15.3 scripts still in the top folder (`restore_backup.py`, `seed_serials.py`, `seed_serials.bat`,
  `import_old.py`, `import_old.bat`, `generators.py`, `proofs.py`, …)? On a host with no `.update.json` they would
  keep running, silently, against the frozen old copies of the serial modules. (They are not needed for revert;
  4.0.0 has them under `tools/`.)
- Does any host keep its own `help/work_instructions` or `help/img` files? The code that reads them ships with no content.

Routes and code that only tests use
- `app.py:2363-2375` `api_rolls_bulk` and `app.py:2543-2579` `api_rolls_done_through`: no page calls them.
- `app.py:2681-2887`, the handheld `/api/rewind/*` section: kept for the planned Android app. Still planned?
- `app.py:3549-3552` priority `position == "top"`; `app.py:1900-1911` `?view=archived`; `app.py:2071` `no_template`;
  unused `/api/meta` keys (`app.py:1380-1398`). Does anything outside the repo call these?
- `app.py:407` `_int(minimum=…)` and `app.py:3674` `match_templates(limit=…)`: no caller passes them.
- `app.py:4482, 4519, 4563`: `btw_templates.thumbnail_path` is written and never read.
- `jobmanager/output/rollprint.py:144` `wait_idle`, `jobmanager/proofs/proof_library.py:811` `open_count`,
  `sheet_serials.py:244` `history`: used only by tests.
- `templates/index.html:540` `.rstate.s-paused` (never applied), line 3769 `end_serial`, 18 element ids nothing reads.
- `static/proofs/label-engine.js:51` `PART`, `PBITS`, `IBITS`: the file header asks not to tidy the ported code.

Never delete on this audit's evidence
- `migrations.py` steps 1–15 and the "older database" and old backup format branches.
- `tools/import_old.py`: `restore_backup.py` imports `merge_registry` from it.
- `tools/seed_serials.py`: open pull request #159 removes it; that is its own decision.
- The registry line format is parsed in four places with small differences. Do not unify here.

Docs and housekeeping
- `docs/superpowers/` (40 design records, 325 KB, never shipped) and `docs/proofs/Label_Spec_Builder.html` (222 KB
  prototype): keep as history, archive or delete?
- `jobmanager/proof_todo.py` and `jobmanager/job_proof.py` plainly belong in `jobmanager/proofs/`. Left out: no
  root gain, and a later in-package move has the same stale-copy question.
- Unused imports in tests (ruff: 8 findings in 6 test files) and the copy-pasted test helpers.
- `.gitignore`: add `release-notes.md`; lines 7, 15, 24 match nothing the code creates.
- `.gitattributes`: no `*.bat eol=crlf` rule (works today).
- `README.md` stale spots: lines 5, 38, 70, 72, 73, 136. `encoding-floor-sandbox/SKILL.md:73-80` names old UI text.
- `requirements.txt` has open-ended ranges and no lock file.
- `static/fonts/`: the six Bogle fonts carry another company's exclusive-use notice and the repo has no LICENSE file.
- Small leftovers: `mock_demo/run_mock.py:39`, `tests/test_update.py:33`, `templates/_theme_init.html:1`,
  `new_install.bat:5-6`.

Most of this list came from the audit and was not re-checked by the critics.

## 8. What was run, and what was not

Run (all in the `mock_demo` sandbox, in pytest temp folders, or in throwaway clones outside the repo):

- Baseline full suite on the untouched repo: **1678 passed**, 4 warnings.
- Sandbox on port 5051: 42 GET routes recorded (40 × 200, 1 × 204, 1 × 404) to compare after the change.
- Audit: 11 agents (dependency graph, dead code, bloat, constraints, two layout designs, one synthesis).
- Critics: 9 agents. Three on the delete list, two on the move map, one on the layout, one full rehearsal,
  one host update simulation, one completeness check.
- Rehearsal: all 8 commits in a clone; **1678 passed after each one**. With the extra tests: **1688 passed**.
  0 old-name imports left (AST scan of 143 `.py` files).
- Host update simulation: 26 tests, 660 checks, none failing. The real 4.0.0 updater installing the reorganised
  release on a host with and without `.update.json`; revert; update again; a failed update rolling back; the app
  running as a real server in a temp folder while the old updater stops and replaces it; updaters from 3.12.0,
  3.15.2 and 3.19.0; file handling of all 17 released updaters. Serials continued one past the previous end at every
  step, and registry files, database and journal agreed.
- Mutation checks: a wrong `INLAY_ART` path, a missed import in a tool, and a missed import in `app.py` are each
  caught by a test.

Not run:

- Nothing was run against live data, the share, the real `app.py` or port 5050.
- No `.bat` file, no Windows, no `pip` during the simulated updates (the download and pip steps were replaced).
- `tests/update_rehearsal.py` (it has a Linux mode; nobody ran it). The Windows job on the pull request covers it.
- `--apply` of any restore or seed tool. Previews only.
- Python 3.10 (local runs were 3.13; CI covers 3.10).
- A browser look at the page after the `.rt-alert` removal.
- A host whose database or registry is on the share or outside the app folder.
- The "hold `db.py`" and "hold serials" variants in the host simulation (tests only).
- There is no build, linter config or type checker in the repo, so none is reported as passed.

Corrections the critics made to my first draft, already applied above: the release note no longer tells anyone to
delete files by hand (that broke revert in the simulation); the ruff numbers need `--exclude tests` (23 findings
with tests, 4 without); the release tags do exist locally; one line number (`host_stop.py:63`, not 62).

## 9. Open pull requests that overlap

Checked on GitHub today. `main` is at `3c4b317`, the same commit this plan was built on.

| PR | Touches | Effect |
|----|---------|--------|
| #159 | `serial_store.py` (comment), removes `tools/seed_serials.py`, README files table | Git follows the rename. If it merges first, drop the `seed_serials.py` edit in move 10. README row conflict, trivial. |
| #151 | `serial_registry.py`, `migrations.py`, `app.py` | Edits carry over to the new paths. |
| #153, #146 | `migrations.py`, `app.py` | Same. #146 also changes the `from safe import …` line in `app.py`: a real conflict, one line. |
| #149 | `app.py`, `proof_renewals.py` | Makes delete items 1 and 3 itself, identically. |
| #157, #156, #155, #154, #139, #107 | `app.py`, `templates/index.html` | Possible small conflicts near the import block. The `.rt-alert` lines are not touched by any of them. |
| #152 | none of these files | No overlap. |

After the reorg merges, a pull request that still imports a moved module by its old name fails
`tests/test_update_contract.py` in CI, so a missed rebase is loud.
