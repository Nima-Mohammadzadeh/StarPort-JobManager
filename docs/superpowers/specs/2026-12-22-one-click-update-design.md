# One-click update and revert: design

Status: approved 2026-12-22, in its shorter form.

## Why
Updating the host PC means copying files over by hand, and there is no easy way back. Releases are tested before they are
published, so the updater doesn't test them again. It has to make two things easy: get the latest, and go back.

**It has failed if** it loses or changes live data, or lets a serial be used twice.

## Approaches
- **Release zip and two files to double-click (picked).** No git on the host and no change to the app.
- `git pull`: needs git and a converted install, and local edits can block it.
- A button in the app: the app would replace itself while running, and anyone on the network could press it.

## `update.bat`
1. Find the highest version tag on GitHub (`3.9.0` or `v3.9.0`), never `main`. Stop if it is already installed.
2. Download it and check it is complete and is that version.
3. Show both versions and what's new, and ask once.
4. Ask for the Job Manager window to be closed, and wait until it is.
5. Make a backup with the installed app's own backup, which checks itself. Stop if it fails.
6. Save the current app files and a copy of the database in `backups/before-update-<version>-<time>/`.
7. Install the requirements, replace the app files, upgrade the database and start the app.

## `revert.bat`
Goes back to the version before the last update, without internet. It asks once, waits for the app to close, makes a backup,
puts the saved files back and starts the app. The database decides whether it can:

| Since the update | Result |
|---|---|
| The database version is the same | Reverts and keeps all data |
| The version changed, nothing else did | Reverts and puts the saved database back |
| The version changed and something was entered | Stops: going back would lose that work. Release a fix instead |

To tell the two apart, the updater runs the database upgrade itself before starting the app, and keeps a copy taken right
after it. Any difference from that copy counts as something entered, apart from the BarTender template list, which the app
rebuilds from the folders. When there is no copy to compare with, revert stops.

## Files
- **Never touched:** `config.ini`, the database, `serial_registry/`, `template_thumbnails/`, `label_fonts/`, and `backups/`, which
  is only added to. A release that contains one of these is refused.
- **Removed:** only files the previous update installed that the new release no longer has. The first update removes nothing.
- Other files are left alone.

## If it stops partway
Before the files are replaced, nothing has changed. If replacing them or upgrading the database fails, the old files and
database go back straight away, which is safe because the app hasn't been opened. After that, `revert.bat` is the way back.

If the window is closed or the power goes in the middle, `update.bat` refuses until `revert.bat` has put the old version back.
The updater holds the app's port while it works, so nobody can use the app in the middle. Don't open `run.bat` during an
update: it can't serve anyone, but it would still run its start-up steps on the database.
