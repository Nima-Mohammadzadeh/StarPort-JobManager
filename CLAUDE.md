# Job Manager

Flask app (`app.py`, templates in `templates/`) that tracks RFID label jobs, serial ranges and rolls for the
encoding team. One host PC runs it on port 5050; everyone else uses a browser.

# Never touch production data or serials

- Never run the real `app.py`, `run.bat`, `run.sh`, `update.bat`, `revert.bat`, `new_install.bat`, or the scripts in `tools/`
  (`seed_serials.py`, `import_old.py`, `restore_backup.py`) against a real install. Starting the real app can create folders on the share, start
  backups and write to the real serial registry.
- Never read from or write to `local.db`, `serial_registry/`, `backups/`, a real `config.ini`, or any `Z:` /
  `\\10.44.4.15` path. These hold live customer jobs and the serial history.
- Serial numbers must never be reused. Treat any change to serials, the registry, the journal, backups or
  restore as high risk and cover it with tests.
- Never stop the process on port 5050 (the real app). The sandbox is on 5051.
- `.claude/settings.json` and `.claude/hooks/guard_live_data.py` enforce these. The hook reads command text, so a script that
  opens live data can still get past it: the rules above apply either way.

# Running it: the mock_demo sandbox

```bash
python mock_demo/run_mock.py            # http://127.0.0.1:5051, seeds demo data on first run
python mock_demo/run_mock.py --reset    # throw the demo data away and re-seed
```

- Everything lives under `mock_demo/site/` (git-ignored): its own `config.ini`, `demo.db`, serial registry,
  job folders, backups and mock BarTender templates.
- Code, `templates/` and `help/` are re-copied on every start, so restart after any edit.
- Add demo scenarios in `mock_demo/seed_demo.py` (it goes through the app's own API), not by editing the db.
- Launch config: `.claude/launch.json` (`mock-demo`). For UI checks follow the `encoding-floor-sandbox` skill.

# Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q -n auto --basetemp=<scratch dir>
node --test tests/<name>_test.js        # front-end logic tests; pytest also runs them when node is installed
```

- Every test copies the app into a temp folder with its own database, registry, job folders and backups
  (`tests/conftest.py`), so nothing real is touched. Use the `jm` fixture for new tests. A test that imports app code
  from the repo itself fails; for a module that stands alone use `source.load("jobmanager.ribbon")` (`tests/source.py`).
- `tests/no_share.py` keeps tests off the share: `Z:` and network paths look unplugged, and a test that uses one fails.
- Keep `--basetemp=...`. `pytest.ini` sets `tmp_path_retention_policy = none`: without it pytest keeps old copies and
  can fill the disk.
- The Tests workflow runs the suite on every pull request (Windows and Linux).
  It also runs the real `update.bat` and `revert.bat` of released versions on Windows (`tests/update_rehearsal.py`).
- The updater already on the host PC installs the new release and then calls into it, so `app.py`, `config.py`,
  `run.bat`, `VERSION` and `requirements.txt` stay in the top folder and `app.init_db`, `app.make_backup`,
  `app.get_settings`, `app.SS` keep their names (`tests/test_update_contract.py`). Other modules go in `jobmanager/`
  (proofs, help and output have their own folders there) and are imported by their full path, `from jobmanager import holds`,
  never `import holds`: a file loaded under two names would have two locks.
- `-n auto` runs the tests on every CPU core; leave it off to run one at a time. Tests must not depend on each other.
- The full suite takes about two and a half minutes. The slowest tests are `tests/test_mock_demo.py` (about 20 s: it
  seeds the whole demo sandbox) and `tests/test_go2.py` (about 15 s: it writes a 100,050-row GO2 sheet on purpose to
  prove the E2004 prefix never drifts. Do not shrink that number).
- Run the tests that cover what you changed while iterating, then the full suite before opening a PR.

# Answering questions

- Lead with the direct answer, then only the detail needed to act on it.
- Say what you actually ran (sandbox, tests) and what you did not. Never claim something was checked
  against live data.

# Review findings

- Fix every review finding before calling the work done, then re-run the tests.
- If one can't be fully fixed, say so in that first report, with why and what could go wrong. Never leave it for the
  person to ask about.

# Release rules

- Every user-visible change adds a line to `CHANGELOG.md` under **Unreleased** (Added / Changed / Fixed),
  in the same pull request. Do not bump the version in feature PRs; that keeps open PRs from conflicting.
- A release is its own small PR: move the Unreleased lines under `## [X.Y.Z] - date`, set `APP_VERSION`
  in `app.py`, `VERSION` and the README title to the same number (the `release` skill). Once it is merged,
  `.github/workflows/release.yml` runs the tests and tags it `vX.Y.Z`. `update.bat` only offers tagged versions,
  so check that the run passed.
- Features = MINOR, fixes only = PATCH, breaking = MAJOR.

# Commits and pull requests

- Follow the `write-pull-request` skill and `.github/pull_request_template.md`.
- Keep commit messages and docs short and plain.
- A pull request description lists every change in detail: what it does, where it shows, and what does not change.
- Commit and merge messages are a simple bullet list, like patch notes: one line per change a user would notice.
- In commits, say what changed and why, not what the diff already shows.
- Name branches `type/short-topic` (see the skill).
