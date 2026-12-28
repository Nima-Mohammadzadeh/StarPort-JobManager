# Restoring Job Manager from a backup

For emergencies only: the database is damaged or lost, the host PC was replaced, or the
serial registry folder was deleted. Day to day you never need this.

## What a backup holds

Every zip in the backup folder is a full snapshot of what the app owns: the app database,
every serial registry file, a copy of the serial journal, the log and journal of every customer
data sheet series (CDO, Venture Research, Excelta...), template previews, config.ini and
a manifest. Each one was checked when it was made: a zip is only named `backup_...zip` if
its serial registry covers every serial that was in use, and its data sheet records cover the
highest number of every data sheet series. Zips that failed the check are
named `failed_backup_...zip` and should not be used.

Job folders and Master Templates are on the share, which IT backs up. A restore does not touch them.

## Steps

1. Close the Job Manager window on the host PC (the app must not be running).
2. In the backup folder, pick the newest `backup_...zip`.
3. Drag it onto `restore_backup.bat` in the app folder. A preview shows what is in the
   backup, what is there now, and how many serial lines will be added.
4. Press Y to restore. If the current database has jobs created or changed since the
   backup, you are asked:
   - **K, keep (recommended):** those jobs, their rolls and notes come along.
   - **D, drop:** the backup's jobs are used exactly. Dropped jobs are listed in
     `restore_log.txt`; their serials stay used and their folders on the share stay.
   If nothing changed since the backup, there is no question.
5. Start Job Manager with `run.bat`, then open Settings and press **Back up now**.

## What it will never do

- Serial numbers never go backwards. The registry is merged (no line is removed) and every
  serial range in the current database is kept. After the restore it checks every UPC and
  stops with a warning if any next serial is lower than before.
- Data sheet numbers (CDO, Venture Research, Excelta...) never go backwards either: their logs
  are merged, every range in the current database is kept, and it stops with a warning if any
  series' next number is lower than before.
- Job numbers never go backwards.
- Proofs are never lost. Proofs, approvals and inlays added since the backup stay, whether you keep or drop
  jobs. Proofs only the backup has are added.
- The stock list, suggestions, Help tips (with photos and history), page feedback and "Later" reminders stay as they are now, whether
  you keep or drop jobs. What only the backup has is added.
- The ribbon count and its history stay as they are now. The backup's are used only when nothing was ever counted here; reorder points set here are kept.
- Sign-in accounts stay as they are now, so a removed account or an old password never comes back, and everyone signs
  in again. The backup's accounts are used only where there are none to go by (a new PC, or a damaged database);
  check them there with `users.bat`.
- A backup from an older version is brought up to date first, so newer details such as a job's ribbon and material fit in.
- If the current database is damaged and can't be read, only what the backup holds comes back, plus every serial still
  in the registry and journal. The damaged file is saved too.
- It never overwrites without a copy: everything that was there is saved first in
  `restore_safety_<date>` next to the app, with `restore_log.txt`.
- It keeps your current config.ini. If the backup's differs, it is saved beside it as
  `config.ini.from-backup` (on a new PC with no config.ini, the backup's is used).

## Undoing a restore

Close the app, copy `local.db`, the `serial_registry` folder and `config.ini` back from the
`restore_safety_<date>` folder, and start the app. Copying the registry back is safe: the
app also keeps every range in the database and the journal, and always uses the highest.

## Command line

    python tools/restore_backup.py "<zip>"                     preview only
    python tools/restore_backup.py "<zip>" --apply             restore, asks if needed
    python tools/restore_backup.py "<zip>" --apply --keep-new-work
    python tools/restore_backup.py "<zip>" --apply --drop-new-work
    python tools/restore_backup.py "<zip>" --apply --allow-unverified   only if no good backup exists
